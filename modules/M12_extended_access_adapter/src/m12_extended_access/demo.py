from pathlib import Path
from typing import override

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.contracts import AcquisitionTarget
from m12_extended_access.access import AccessSettings, ExtendedAccessAdapter, SourcePlan
from m12_extended_access.contracts import (
    AdapterSelectors,
    ExtendedSourceEntry,
    HandoffDecision,
    HandoffNotice,
    OperatorHandoff,
    RequestDelayRange,
)
from m12_extended_access.playwright_driver import PlaywrightLauncher
from m12_extended_access.selftest.server import TEST_DOI, PortalTestServer

DEMO_TIMEOUT_SECONDS: int = 300
DEMO_PAGE_SECONDS: float = 15.0
RESUMED_LINE: str = "Resumed after operator action"


class SignInWaitHandoff(OperatorHandoff):
    def __init__(self, server: PortalTestServer) -> None:
        self._server = server
        self.answered: bool = False

    @override
    def request(self, notice: HandoffNotice) -> HandoffDecision:
        print(f"{notice.instruction}: {notice.page_url}", flush=True)
        print("Click Sign in in the browser window.", flush=True)
        if self._server.app.signed_in.wait(timeout=notice.timeout_seconds):
            self.answered = True
            return HandoffDecision(action="done")
        return HandoffDecision(action="timed_out")


def _demo_adapter(
    context: RuntimeContext, server: PortalTestServer, handoff: SignInWaitHandoff
) -> ExtendedAccessAdapter:
    plan = SourcePlan(
        name="demo_sign_in",
        entry=ExtendedSourceEntry(
            enabled=True,
            adapter="demo_sign_in",
            base_url=server.url("/signin"),
            supported_identifiers=("doi",),
        ),
        selectors=AdapterSelectors(
            download_link="a[href$='.pdf']",
            challenge_indicators=("input[type='password']",),
        ),
        urls=(server.url("/signin"),),
    )
    settings = AccessSettings(
        execution_mode="review_plan",
        delay=RequestDelayRange(min=0.0, max=0.2),
        handoff_timeout_seconds=DEMO_TIMEOUT_SECONDS,
    )
    launcher = PlaywrightLauncher(context.paths.browsers_dir, DEMO_PAGE_SECONDS)
    return ExtendedAccessAdapter(context, (plan,), settings, handoff, launcher)


def run_demo_handoff(app_root: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="cli")
    server = PortalTestServer()
    server.start()
    try:
        with open_runtime(request) as context:
            handoff = SignInWaitHandoff(server)
            target = AcquisitionTarget(
                canonical_id=CanonicalSourceId(f"doi:{TEST_DOI}"),
                source_kind="academic_paper",
                title="Demo sign-in source",
                doi=TEST_DOI,
            )
            result = _demo_adapter(context, server, handoff).find(target)
    finally:
        server.stop()
    if handoff.answered and result.status == "resolved_url":
        print(RESUMED_LINE, flush=True)
        return 0
    print(f"Demo ended without operator action: {result.detail}", flush=True)
    return 1
