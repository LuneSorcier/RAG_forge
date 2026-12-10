import json
from collections.abc import Callable
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m11_staging_guard.contracts import MODULE_ID, DestinationPolicy, DownloadLimits
from m11_staging_guard.selftest.checks_download import (
    SELF_TEST_MAX_ATTEMPTS,
    SELF_TEST_MAX_BYTES,
    SELF_TEST_TIMEOUT_SECONDS,
    SELF_TEST_USER_AGENT,
    SelfTestCheck,
    SelfTestLab,
    check_byte_limit,
    check_extended_route,
    check_failing_retries,
    check_leftover_removed,
    check_normal_download,
    check_stalled_server,
)
from m11_staging_guard.selftest.checks_guard import (
    check_crash_cleanup,
    check_private_network_refused,
    check_second_build_busy,
    check_undeletable_stops_build,
)
from m11_staging_guard.selftest.server import StagingTestServer

TEST_KEY_SECRET: str = "RAG_FORGE_LLM_API_KEY"

type CheckProbe = Callable[[SelfTestLab], SelfTestCheck]


def _planned_probes() -> tuple[CheckProbe, ...]:
    return (
        check_leftover_removed,
        check_normal_download,
        check_byte_limit,
        check_stalled_server,
        check_failing_retries,
        check_extended_route,
        check_second_build_busy,
        check_crash_cleanup,
        check_private_network_refused,
        check_undeletable_stops_build,
    )


def _open_lab(context: RuntimeContext) -> SelfTestLab:
    server = StagingTestServer()
    server.start()
    limits = DownloadLimits(
        max_bytes=SELF_TEST_MAX_BYTES,
        timeout_seconds=SELF_TEST_TIMEOUT_SECONDS,
        max_attempts=SELF_TEST_MAX_ATTEMPTS,
    )
    loopback_policy = DestinationPolicy(
        user_agent=SELF_TEST_USER_AGENT,
        allowed_loopback_ports=(server.port,),
    )
    strict_policy = DestinationPolicy(user_agent=SELF_TEST_USER_AGENT)
    return SelfTestLab(
        context=context,
        server=server,
        limits=limits,
        loopback_policy=loopback_policy,
        strict_policy=strict_policy,
    )


def _run_all_checks(context: RuntimeContext) -> list[SelfTestCheck]:
    context.secret(TEST_KEY_SECRET)
    lab = _open_lab(context)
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
        lab.server.stop()
    return checks


def run_m11_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        checks = _run_all_checks(context)
        passed_count = sum(1 for item in checks if item.passed)
        context.logger.event(
            MODULE_ID,
            "INFO",
            "selftest_finished",
            {"passed": passed_count, "total": len(checks)},
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [item.model_dump(mode="json") for item in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
