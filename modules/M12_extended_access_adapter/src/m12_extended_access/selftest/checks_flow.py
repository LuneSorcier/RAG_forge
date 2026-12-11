import time
from types import MappingProxyType
from typing import TYPE_CHECKING

from m11_staging_guard.api import open_staging_guard
from m11_staging_guard.contracts import AcquisitionTarget, ExtendedAccessPort, StagingOutcome
from m12_extended_access.selftest.lab import (
    HANDOFF_TIMEOUT_SECONDS,
    M12Lab,
    RecordingHandoff,
    SelfTestCheck,
    SilentOperatorHandoff,
    SourceSpec,
    doi_target,
    isbn_target,
    lab_limits,
)

if TYPE_CHECKING:
    from m02_runtime.contracts import JsonValue

SENTENCE_PORTAL: str = (
    'On the test DOI portal, the default "academic_portal" steps find the download link '
    "and hand it to the staging guard"
)
SENTENCE_NEW_PATTERN: str = (
    "A new page pattern added only in the test selector files (search box, result list, "
    "mirror list, download link) works without any code change"
)
SENTENCE_FULL_AUTO: str = (
    "A sign-in page in Full-Auto Mode defers the source for the operator, and the build goes on"
)
SENTENCE_REVIEW_TIMEOUT: str = (
    "In Review-Plan Mode, an operator who does not answer within 3 seconds (test setting) "
    "is treated as no answer, and the source is deferred"
)
SENTENCE_FAILING_ENDPOINT: str = (
    "An endpoint that fails 3 times in a row is skipped for the rest of the run"
)
TIMEOUT_TOLERANCE_SECONDS: float = 0.5
FAILURE_ROUNDS: int = 4
NEW_PATTERN_SELECTORS: MappingProxyType[str, str] = MappingProxyType(
    {
        "search_input": "#find-box",
        "result_items": "ul.hits li a",
        "mirror_links": "div.mirror-list a",
        "download_link": "a.get-file",
    }
)


def _stage(
    lab: M12Lab, adapter: ExtendedAccessPort, targets: tuple[AcquisitionTarget, ...]
) -> list[StagingOutcome]:
    outcomes: list[StagingOutcome] = []
    with open_staging_guard(lab.context, lab_limits(), lab.policy(), adapter) as guard:
        for target in targets:
            with guard.acquire(target) as outcome:
                outcomes.append(outcome)
    return outcomes


def check_portal(lab: M12Lab) -> SelfTestCheck:
    spec = SourceSpec("portal", "academic_portal", lab.server.url("/portal"))
    scenario = lab.scenario("portal", (spec,))
    adapter, _, _ = lab.adapter(scenario, RecordingHandoff(), "full_auto")
    outcome = _stage(lab, adapter, (doi_target("portal"),))[0]
    artifact = outcome.artifact
    expected_url = lab.server.url("/files/paper.pdf")
    passed = (
        outcome.status == "staged"
        and artifact is not None
        and artifact.acquisition_channel == "extended_access"
        and artifact.resolved_url == expected_url
    )
    actual_url = artifact.resolved_url if artifact is not None else outcome.failure_reason
    return SelfTestCheck(
        sentence=SENTENCE_PORTAL,
        passed=passed,
        expected=f"staged through extended_access from {expected_url}",
        actual=f"{outcome.status} from {actual_url}",
    )


def check_new_pattern(lab: M12Lab) -> SelfTestCheck:
    spec = SourceSpec("fresh", "fresh_pattern", lab.server.url("/pattern"), (), ("title",))
    pattern: dict[str, JsonValue] = dict(NEW_PATTERN_SELECTORS)
    local: dict[str, JsonValue] = {"adapters": {"fresh_pattern": pattern}}
    scenario = lab.scenario("new-pattern", (spec,), local)
    adapter, _, _ = lab.adapter(scenario, RecordingHandoff(), "full_auto")
    result = adapter.find(doi_target("pattern"))
    expected_url = lab.server.url("/files/book.pdf")
    visited = all(
        lab.server.hits(path) >= 1
        for path in ("/pattern/results", "/pattern/item/1", "/pattern/mirror/1")
    )
    return SelfTestCheck(
        sentence=SENTENCE_NEW_PATTERN,
        passed=result.status == "resolved_url" and result.resolved_url == expected_url and visited,
        expected=f"resolved_url {expected_url} after search, result and mirror pages",
        actual=f"{result.status} {result.resolved_url} visited_all={visited}",
    )


def check_full_auto_defers(lab: M12Lab) -> SelfTestCheck:
    gated = SourceSpec("gated", "academic_portal", lab.server.url("/signin"), (), ("isbn",))
    open_portal = SourceSpec("portal", "academic_portal", lab.server.url("/portal"))
    scenario = lab.scenario("full-auto", (gated, open_portal))
    handoff = RecordingHandoff()
    adapter, _, _ = lab.adapter(scenario, handoff, "full_auto")
    outcomes = _stage(lab, adapter, (isbn_target(), doi_target("after-sign-in")))
    statuses = [outcome.status for outcome in outcomes]
    return SelfTestCheck(
        sentence=SENTENCE_FULL_AUTO,
        passed=statuses == ["deferred_human", "staged"] and handoff.calls == 0,
        expected="deferred_human then staged, 0 operator prompts",
        actual=f"{statuses}, operator prompts={handoff.calls}",
    )


def check_review_timeout(lab: M12Lab) -> SelfTestCheck:
    gated = SourceSpec("gated", "academic_portal", lab.server.url("/signin"))
    scenario = lab.scenario("review-plan", (gated,))
    handoff = SilentOperatorHandoff()
    adapter, _, launcher = lab.adapter(scenario, handoff, "review_plan")
    started = time.monotonic()
    result = adapter.find(doi_target("review"))
    elapsed = time.monotonic() - started
    timeouts = [notice.timeout_seconds for notice in handoff.notices]
    passed = (
        result.status == "handoff_deferred"
        and timeouts == [HANDOFF_TIMEOUT_SECONDS]
        and elapsed >= HANDOFF_TIMEOUT_SECONDS - TIMEOUT_TOLERANCE_SECONDS
        and launcher.headless_requests[-1:] == [False]
    )
    return SelfTestCheck(
        sentence=SENTENCE_REVIEW_TIMEOUT,
        passed=passed,
        expected=f"handoff_deferred after one {HANDOFF_TIMEOUT_SECONDS}s operator prompt",
        actual=f"{result.status} after prompts={timeouts} in {elapsed:.1f}s",
    )


def check_failing_endpoint(lab: M12Lab) -> SelfTestCheck:
    backup = lab.server.url("/portal")
    spec = SourceSpec("flaky", "academic_portal", lab.server.url("/empty"), (backup,))
    scenario = lab.scenario("failing-endpoint", (spec,))
    adapter, _, _ = lab.adapter(scenario, RecordingHandoff(), "full_auto")
    probe_hits = lab.server.hits("/empty")
    statuses = [adapter.find(doi_target(f"round-{index}")).status for index in range(4)]
    tries = lab.server.hits("/empty") - probe_hits
    passed = tries == 3 and statuses == ["resolved_url"] * FAILURE_ROUNDS
    return SelfTestCheck(
        sentence=SENTENCE_FAILING_ENDPOINT,
        passed=passed,
        expected=f"3 tries of the failing endpoint over {FAILURE_ROUNDS} lookups, all resolved",
        actual=f"{tries} tries, results={statuses}",
    )
