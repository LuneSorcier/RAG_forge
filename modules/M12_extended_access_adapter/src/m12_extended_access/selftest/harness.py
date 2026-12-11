import json
from collections.abc import Callable
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m12_extended_access.contracts import MODULE_ID
from m12_extended_access.selftest.checks_flow import (
    check_failing_endpoint,
    check_full_auto_defers,
    check_new_pattern,
    check_portal,
    check_review_timeout,
)
from m12_extended_access.selftest.checks_setup import (
    check_missing_download_link,
    check_no_addresses,
    check_rotation,
    check_unconfigured,
)
from m12_extended_access.selftest.lab import M12Lab, SelfTestCheck
from m12_extended_access.selftest.server import PortalTestServer

TEST_KEY_SECRET: str = "RAG_FORGE_LLM_API_KEY"

type CheckProbe = Callable[[M12Lab], SelfTestCheck]


def _planned_probes() -> tuple[CheckProbe, ...]:
    return (
        check_unconfigured,
        check_rotation,
        check_portal,
        check_new_pattern,
        check_missing_download_link,
        check_full_auto_defers,
        check_review_timeout,
        check_failing_endpoint,
        check_no_addresses,
    )


def _run_all_checks(context: RuntimeContext) -> list[SelfTestCheck]:
    context.secret(TEST_KEY_SECRET)
    server = PortalTestServer()
    server.start()
    lab = M12Lab(context=context, server=server)
    checks: list[SelfTestCheck] = []
    try:
        for probe in _planned_probes():
            check = probe(lab)
            context.logger.event(
                MODULE_ID,
                "INFO" if check.passed else "ERROR",
                "selftest_check",
                {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
            )
            checks.append(check)
    finally:
        server.stop()
    return checks


def run_m12_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        checks = _run_all_checks(context)
        passed_count = sum(1 for item in checks if item.passed)
        context.logger.event(
            MODULE_ID, "INFO", "selftest_finished", {"passed": passed_count, "total": len(checks)}
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [item.model_dump(mode="json") for item in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
