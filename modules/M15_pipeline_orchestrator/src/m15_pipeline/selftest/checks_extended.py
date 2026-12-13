from m02_runtime.api import RuntimeContext
from m11_staging_guard.api import open_staging_guard
from m11_staging_guard.contracts import StagingOutcome
from m15_pipeline.contracts import DoctorCommand, PipelineEvent, WarningRaised
from m15_pipeline.doctor import run_doctor
from m15_pipeline.events import EventEmitter
from m15_pipeline.extended import production_extended
from m15_pipeline.selftest.lab import ScriptedPrompt, SelfTestCheck, verdict
from m15_pipeline.selftest.portal import (
    PortalLab,
    open_portal_lab,
    portal_limits,
    portal_target,
)

ENDPOINT_WARNING: str = "Check config/extended_sources_config.yaml"
EXTENDED_SENTENCE: str = (
    "With extended access configured for the test portal, a source with no open link is "
    "downloaded through it"
)
UNREACHABLE_SENTENCE: str = (
    'An unreachable extended endpoint gives the warning "Check config/extended_sources_config.yaml"'
    " and the build goes on with open sources"
)
BROWSER_SENTENCE: str = "The health check also lists the automation browser"


def _stage_one(
    lab: PortalLab, scenario: RuntimeContext, events: list[PipelineEvent]
) -> StagingOutcome:
    emitter = EventEmitter(scenario, events.append)
    port = production_extended(scenario, emitter, ScriptedPrompt(), "full_auto")
    guard_scope = open_staging_guard(lab.context, portal_limits(), lab.policy(), port)
    with guard_scope as guard, guard.acquire(portal_target()) as outcome:
        return outcome


def check_extended_download(context: RuntimeContext) -> SelfTestCheck:
    with open_portal_lab(context) as lab:
        events: list[PipelineEvent] = []
        outcome = _stage_one(lab, lab.scenario("portal", "/portal"), events)
        artifact = outcome.artifact
        channel = artifact.acquisition_channel if artifact is not None else "none"
        expected_url = lab.url("/files/paper.pdf")
        resolved = artifact.resolved_url if artifact is not None else "none"
    actual = f"status={outcome.status} channel={channel} url={resolved}"
    expected = f"status=staged channel=extended_access url={expected_url}"
    return verdict(EXTENDED_SENTENCE, expected, actual)


def check_unreachable_endpoint(context: RuntimeContext) -> SelfTestCheck:
    with open_portal_lab(context) as lab:
        events: list[PipelineEvent] = []
        outcome = _stage_one(lab, lab.scenario("down", "/down"), events)
    warnings = tuple(event.message for event in events if isinstance(event, WarningRaised))
    actual = f"warnings={'|'.join(warnings)} staged={outcome.status == 'staged'}"
    expected = f"warnings={ENDPOINT_WARNING} staged=False"
    return verdict(UNREACHABLE_SENTENCE, expected, actual)


def check_browser_listed(context: RuntimeContext) -> SelfTestCheck:
    with open_portal_lab(context) as lab:
        checks = run_doctor(lab.scenario("doctor", "/portal"), DoctorCommand()).checks
    browser = tuple(check for check in checks if check.name == "browser")
    marked = all(check.detail.startswith(("OK", "MISSING")) for check in browser)
    states = " ".join(f"{check.name}={'OK' if check.ok else 'MISSING'}" for check in browser)
    actual = f"count={len(checks)} browser_listed={len(browser) == 1} marked={marked}"
    check = verdict(BROWSER_SENTENCE, "count=8 browser_listed=True marked=True", actual)
    return check.model_copy(update={"actual": f"{actual} ({states})"})
