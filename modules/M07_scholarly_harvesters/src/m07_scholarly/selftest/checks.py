import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field, SecretStr

from m02_runtime.api import RuntimeContext, write_secret
from m02_runtime.contracts import LanguageCode
from m06_harvest_core.api import build_http_client, run_harvest
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    FixtureMode,
    HarvestProvider,
    ProviderHttpError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m07_scholarly.factory import build_scholarly_providers, build_unpaywall_locator
from m07_scholarly.fixtures_spec import (
    FIXTURE_RESULT_COUNT,
    PLOS_ONE_FIXTURE_DOI,
    english_fixture_query,
    japanese_fixture_query,
)
from m07_scholarly.selftest.fake_http import SpyHttpClient

UNPAYWALL_SENTENCE: str = (
    "The open-access lookup (Unpaywall) found 1 open PDF link for a recorded PLOS ONE article"
)
CORE_SKIP_SENTENCE: str = (
    "CORE without a key is skipped as not configured; the other 6 sources still return results"
)
OPENALEX_JA_SENTENCE: str = (
    "An OpenAlex search in Japanese asks only for Japanese-language works, "
    "and its results are labelled Japanese"
)

PROVIDER_CHECKS: tuple[tuple[str, str], ...] = (
    ("openalex", "OpenAlex: 10 of 10 recorded results read correctly"),
    ("crossref", "Crossref: 10 of 10 recorded results read correctly"),
    ("semantic_scholar", "Semantic Scholar: 10 of 10 recorded results read correctly"),
    ("pubmed", "PubMed: 10 of 10 recorded results read correctly"),
    ("arxiv", "arXiv: 10 of 10 recorded results read correctly"),
    ("core", "CORE (with a test key): 10 of 10 recorded results read correctly"),
    ("doaj", "DOAJ: 10 of 10 recorded results read correctly"),
)
CORE_SECRET_NAME: str = "RAG_FORGE_CORE_API_KEY"
OTHER_PROVIDER_COUNT: int = 6


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Check text without the [PASS] prefix, in golden order")
    passed: bool = Field(description="True when the observed behaviour matched the expectation")
    expected: str | None = Field(default=None, description="What a passing run shows")
    actual: str | None = Field(default=None, description="What this run showed")


@dataclass(frozen=True)
class SelfTestLab:
    context: RuntimeContext
    fixtures_dir: Path
    work_dir: Path
    test_key: str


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
        return SelfTestCheck(
            sentence=sentence,
            passed=False,
            expected="the check runs to the end",
            actual=f"{type(error).__name__}: {error}",
        )


def _find_provider(providers: tuple[HarvestProvider, ...], name: str) -> HarvestProvider:
    for item in providers:
        if item.name == name:
            return item
    message = f"Provider {name} not registered"
    raise LookupError(message)


def _is_valid_candidate(
    candidate: DiscoveredCandidate,
    provider: HarvestProvider,
    expected_lang: LanguageCode,
) -> bool:
    has_basics = (
        candidate.provider_name == provider.name
        and candidate.provider_priority_rank == provider.priority_rank
        and candidate.source_kind == "academic_paper"
        and bool(candidate.title.strip())
        and candidate.landing_url.startswith(("http://", "https://"))
    )
    no_jats = "<jats:" not in candidate.abstract_or_snippet
    return has_basics and no_jats and candidate.language == expected_lang


def check_recorded_provider(lab: SelfTestLab, provider_name: str, sentence: str) -> SelfTestCheck:
    write_secret(lab.context, CORE_SECRET_NAME, SecretStr(lab.test_key))
    provider = _find_provider(build_scholarly_providers(lab.context), provider_name)
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / provider_name)
    http = build_http_client(lab.context, mode)
    batch = run_harvest(lab.context, english_fixture_query(), (provider,), http)
    status = batch.provider_statuses[0].status
    valid_count = sum(1 for item in batch.candidates if _is_valid_candidate(item, provider, "en"))
    expected = f"status=ok, {FIXTURE_RESULT_COUNT}/{FIXTURE_RESULT_COUNT} valid candidates"
    actual = f"status={status}, {valid_count}/{len(batch.candidates)} valid candidates"
    passed = (
        status == "ok"
        and len(batch.candidates) == FIXTURE_RESULT_COUNT
        and valid_count == FIXTURE_RESULT_COUNT
    )
    return SelfTestCheck(sentence=sentence, passed=passed, expected=expected, actual=actual)


def check_unpaywall_plos_one(lab: SelfTestLab) -> SelfTestCheck:
    locator = build_unpaywall_locator(lab.context)
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / "unpaywall")
    http = build_http_client(lab.context, mode)
    links = locator.locate(PLOS_ONE_FIXTURE_DOI, http)
    is_plos_pdf = (
        bool(links)
        and links[0].startswith("https://")
        and "plos" in links[0].lower()
        and "type=printable" in links[0].lower()
    )
    expected = "PLOS ONE open PDF link ranked first"
    actual = f"{len(links)} link(s): {links[0] if links else 'none'}"
    return SelfTestCheck(
        sentence=UNPAYWALL_SENTENCE, passed=is_plos_pdf, expected=expected, actual=actual
    )


def _merge_provider_fixtures(fixtures_dir: Path, merged_dir: Path) -> Path:
    merged_dir.mkdir(parents=True, exist_ok=True)
    for provider_name, _ in PROVIDER_CHECKS:
        source_folder = fixtures_dir / provider_name
        if not source_folder.is_dir():
            continue
        for fixture_file in source_folder.glob("*.json"):
            shutil.copy2(fixture_file, merged_dir / fixture_file.name)
    return merged_dir


def check_core_skipped_others_ok(lab: SelfTestLab) -> SelfTestCheck:
    write_secret(lab.context, CORE_SECRET_NAME, SecretStr(""))
    providers = build_scholarly_providers(lab.context)
    merged_dir = _merge_provider_fixtures(lab.fixtures_dir, lab.work_dir / "merged_fixtures")
    http = build_http_client(lab.context, FixtureMode(kind="replay", directory=merged_dir))
    batch = run_harvest(lab.context, english_fixture_query(), providers, http)
    statuses = {item.provider_name: item for item in batch.provider_statuses}
    core_status = statuses["core"].status if "core" in statuses else "missing"
    other_ok = sum(
        1
        for name, _ in PROVIDER_CHECKS
        if name != "core"
        and name in statuses
        and statuses[name].status == "ok"
        and statuses[name].candidate_count == FIXTURE_RESULT_COUNT
    )
    expected = f"core=skipped_unconfigured, {OTHER_PROVIDER_COUNT} other providers ok"
    actual = f"core={core_status}, {other_ok} other providers ok"
    passed = core_status == "skipped_unconfigured" and other_ok == OTHER_PROVIDER_COUNT
    return SelfTestCheck(
        sentence=CORE_SKIP_SENTENCE, passed=passed, expected=expected, actual=actual
    )


def check_openalex_japanese(lab: SelfTestLab) -> SelfTestCheck:
    provider = _find_provider(build_scholarly_providers(lab.context), "openalex")
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / "openalex")
    spy_http = SpyHttpClient(build_http_client(lab.context, mode))
    batch = run_harvest(lab.context, japanese_fixture_query(), (provider,), spy_http)
    filters = [call.params.get("filter") for call in spy_http.calls]
    asked_only_ja = bool(filters) and all(item == "language:ja" for item in filters)
    all_labelled_ja = len(batch.candidates) == FIXTURE_RESULT_COUNT and all(
        item.language == "ja" and item.language_from_record for item in batch.candidates
    )
    expected = f"filters=['language:ja'], {FIXTURE_RESULT_COUNT} candidates labelled ja"
    ja_count = sum(1 for item in batch.candidates if item.language == "ja")
    actual = f"filters={filters}, {ja_count}/{len(batch.candidates)} candidates labelled ja"
    passed = batch.provider_statuses[0].status == "ok" and asked_only_ja and all_labelled_ja
    return SelfTestCheck(
        sentence=OPENALEX_JA_SENTENCE, passed=passed, expected=expected, actual=actual
    )
