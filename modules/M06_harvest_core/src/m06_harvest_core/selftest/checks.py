import time
from collections.abc import Callable

from pydantic import BaseModel, Field

from m06_harvest_core.contracts import (
    FixtureMode,
    HarvestBatch,
    ProviderHttpError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m06_harvest_core.harvest import run_harvest
from m06_harvest_core.selftest.lab import (
    BUSY_RETRY_AFTER_SECONDS,
    RecordingClock,
    SelfTestLab,
    harvest_query,
)
from m06_harvest_core.selftest.providers import LoopbackProvider, LoopbackProviderSpec
from m06_harvest_core.selftest.server import LOOPBACK_HOST

RATE_LIMIT_SENTENCE = (
    'Results from 2 healthy providers are kept when the third answers "429 Too Many Requests"'
)
RETRY_SENTENCE = "The busy provider was retried 3 times, waiting as long as the server asked"
TIMEOUT_SENTENCE = (
    "A provider that hangs is stopped after 2 seconds (test setting) and marked as timed out"
)
UNCONFIGURED_SENTENCE = (
    "A provider with no key is skipped as not configured, and the search continues"
)
DAMAGED_SENTENCE = (
    "A provider that sends a damaged answer is marked as an error, and the others are kept"
)
REPLAY_SENTENCE = "A replayed recording gives the same results as the live test server"
LANGUAGE_SENTENCE = (
    "Searches in English, Japanese and Arabic reach a provider that covers every language as "
    "3 requests and an English-only provider as 1, and each result keeps its language"
)
LOOPBACK_SENTENCE = "No request left this computer"


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Check text without the [PASS] prefix, in golden order")
    passed: bool = Field(description="True when the observed behaviour matched the expectation")
    expected: str | None = Field(default=None, description="What a passing run shows")
    actual: str | None = Field(default=None, description="What this run showed")


def guarded_check(sentence: str, probe: Callable[[], SelfTestCheck]) -> SelfTestCheck:
    try:
        return probe()
    except (
        OSError,
        ValueError,
        RuntimeError,
        LookupError,
        TypeError,
        ProviderNotConfigured,
        ProviderRateLimited,
        ProviderTimeout,
        ProviderResponseInvalid,
        ProviderHttpError,
    ) as error:
        actual = f"{type(error).__name__}: {error}"
        return SelfTestCheck(
            sentence=sentence, passed=False, expected="the check runs to the end", actual=actual
        )


def _statuses(batch: HarvestBatch) -> str:
    return ", ".join(f"{item.provider_name}={item.status}" for item in batch.provider_statuses)


def _verdict(sentence: str, *, passed: bool, expected: str, actual: str) -> SelfTestCheck:
    return SelfTestCheck(sentence=sentence, passed=passed, expected=expected, actual=actual)


def _busy_run(lab: SelfTestLab) -> tuple[HarvestBatch, RecordingClock]:
    if not lab.busy_runs:
        clock = RecordingClock()
        providers = [
            lab.simple_provider("healthy-a", 1),
            lab.simple_provider("healthy-b", 2),
            lab.simple_provider("busy", 3),
        ]
        batch = run_harvest(lab.context, harvest_query(("en",)), providers, lab.live_client(clock))
        lab.busy_runs.append((batch, clock))
    return lab.busy_runs[0]


def check_rate_limited(lab: SelfTestLab) -> SelfTestCheck:
    batch, _ = _busy_run(lab)
    kept = sorted({item.provider_name for item in batch.candidates})
    expected = "healthy-a=ok, healthy-b=ok, busy=rate_limited; candidates from healthy-a, healthy-b"
    actual = f"{_statuses(batch)}; candidates from {', '.join(kept)}"
    return _verdict(
        RATE_LIMIT_SENTENCE, passed=actual == expected, expected=expected, actual=actual
    )


def check_retries(lab: SelfTestLab) -> SelfTestCheck:
    _, clock = _busy_run(lab)
    attempts = len(lab.server.hits("/busy"))
    expected = f"4 requests, waits {[BUSY_RETRY_AFTER_SECONDS] * 3}"
    actual = f"{attempts} requests, waits {clock.sleeps}"
    return _verdict(RETRY_SENTENCE, passed=actual == expected, expected=expected, actual=actual)


def check_timeout(lab: SelfTestLab) -> SelfTestCheck:
    providers = [lab.simple_provider("hang", 1), lab.simple_provider("healthy-a", 2)]
    started = time.monotonic()
    batch = run_harvest(lab.context, harvest_query(("en",)), providers, lab.live_client())
    elapsed = time.monotonic() - started
    in_window = 1.8 <= elapsed <= 3.2
    expected = "hang=timeout, healthy-a=ok after about 2 seconds"
    actual = f"{_statuses(batch)} after {elapsed:.1f} seconds"
    passed = _statuses(batch) == "hang=timeout, healthy-a=ok" and in_window
    return _verdict(TIMEOUT_SENTENCE, passed=passed, expected=expected, actual=actual)


def check_unconfigured(lab: SelfTestLab) -> SelfTestCheck:
    missing_key = lab.context.secret("RAG_FORGE_M06_SELFTEST_MISSING_KEY")
    spec = LoopbackProviderSpec(
        name="keyed",
        priority_rank=1,
        endpoint=lab.endpoint("keyed"),
        requires_key=True,
        api_key=None if missing_key is None else missing_key.get_secret_value(),
    )
    providers = [LoopbackProvider(spec), lab.simple_provider("healthy-a", 2)]
    batch = run_harvest(lab.context, harvest_query(("en",)), providers, lab.live_client())
    expected = "keyed=skipped_unconfigured, healthy-a=ok, 0 requests to keyed, 2 candidates"
    keyed_hits = len(lab.server.hits("/keyed"))
    actual = (
        f"{_statuses(batch)}, {keyed_hits} requests to keyed, {len(batch.candidates)} candidates"
    )
    return _verdict(
        UNCONFIGURED_SENTENCE, passed=actual == expected, expected=expected, actual=actual
    )


def check_damaged(lab: SelfTestLab) -> SelfTestCheck:
    providers = [
        lab.simple_provider("healthy-a", 1),
        lab.simple_provider("damaged", 2),
        lab.simple_provider("healthy-b", 3),
    ]
    batch = run_harvest(lab.context, harvest_query(("en",)), providers, lab.live_client())
    expected = "healthy-a=ok, damaged=error, healthy-b=ok with 4 candidates"
    actual = f"{_statuses(batch)} with {len(batch.candidates)} candidates"
    return _verdict(DAMAGED_SENTENCE, passed=actual == expected, expected=expected, actual=actual)


def check_replay(lab: SelfTestLab) -> SelfTestCheck:
    spec = LoopbackProviderSpec(
        name="healthy-a", priority_rank=1, endpoint=lab.endpoint("healthy-a"), api_key=lab.test_key
    )
    providers = [LoopbackProvider(spec)]
    query = harvest_query(("en", "ja"))
    earlier_hits = len(lab.server.hits("/healthy-a"))
    record_mode = FixtureMode(kind="record", directory=lab.recordings_dir / "healthy-a")
    recorded = run_harvest(lab.context, query, providers, lab.client(record_mode))
    hits_before = len(lab.server.hits())
    replay_mode = FixtureMode(kind="replay", directory=record_mode.directory)
    replayed = run_harvest(lab.context, query, providers, lab.client(replay_mode))
    new_hits = len(lab.server.hits()) - hits_before
    stored = "".join(
        path.read_text(encoding="utf-8") for path in lab.recordings_dir.rglob("*.json")
    )
    recorded_hits = lab.server.hits("/healthy-a")[earlier_hits:]
    keyed = [hit.query.get("key") == lab.test_key for hit in recorded_hits]
    same = (
        recorded.candidates == replayed.candidates
        and len(replayed.candidates) == 4
        and bool(keyed)
        and all(keyed)
    )
    expected = "same 4 candidates, 0 new requests, key absent from recordings"
    key_state = "present in" if lab.test_key in stored else "absent from"
    actual = (
        f"{'same' if same else 'different'} {len(replayed.candidates)} candidates, "
        f"{new_hits} new requests, key {key_state} recordings"
    )
    return _verdict(REPLAY_SENTENCE, passed=actual == expected, expected=expected, actual=actual)


def check_languages(lab: SelfTestLab) -> SelfTestCheck:
    english_only = LoopbackProviderSpec(
        name="english",
        priority_rank=2,
        endpoint=lab.endpoint("english"),
        supported_languages=frozenset({"en"}),
    )
    providers = [lab.simple_provider("every", 1), LoopbackProvider(english_only)]
    batch = run_harvest(
        lab.context, harvest_query(("en", "ja", "ar")), providers, lab.live_client()
    )
    every_langs = [hit.query.get("lang") for hit in lab.server.hits("/every")]
    english_langs = [hit.query.get("lang") for hit in lab.server.hits("/english")]
    kept = len(batch.candidates) == 8 and all(
        item.language is not None and f"({item.language})" in item.title
        for item in batch.candidates
    )
    expected = "every=['en', 'ja', 'ar'], english=['en'], languages kept"
    actual = f"every={every_langs}, english={english_langs}, languages {'kept' if kept else 'lost'}"
    return _verdict(LANGUAGE_SENTENCE, passed=actual == expected, expected=expected, actual=actual)


def check_loopback_only(lab: SelfTestLab) -> SelfTestCheck:
    sent_hosts = {url.split("/")[2].split(":")[0] for url in lab.wire.sent_urls}
    client_hosts = {hit.client_host for hit in lab.server.hits()}
    expected = f"requests sent to {[LOOPBACK_HOST]} from {[LOOPBACK_HOST]}"
    actual = f"requests sent to {sorted(sent_hosts)} from {sorted(client_hosts)}"
    return _verdict(LOOPBACK_SENTENCE, passed=actual == expected, expected=expected, actual=actual)
