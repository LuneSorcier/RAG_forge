import json
from collections.abc import Callable
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import Cancelled, ConfigInvalid, RuntimeOpenRequest
from m15_pipeline.contracts import PackNotFoundError
from m16_cli.contracts import MODULE_ID, CliUsageError, ExitCode
from m16_cli.selftest.checks_build import (
    DEMO_STANDARD_SENTENCE,
    HANDOFF_SENTENCE,
    QUERY_SENTENCE,
    REVIEW_CONFIRM_SENTENCE,
    check_demo_standard,
    check_handoff_terminal_enter,
    check_query_hybrid_search,
    check_review_plan_and_confirm,
)
from m16_cli.selftest.checks_setup import (
    DOCTOR_SENTENCE,
    INIT_SENTENCE,
    INVALID_DEPTH_SENTENCE,
    UNKNOWN_LANG_SENTENCE,
    check_doctor_seven_requirements,
    check_init_saves_and_hides_key,
    check_invalid_depth_refused,
    check_unknown_language_refused,
)
from m16_cli.selftest.lab import CliLab, SelfTestCheck

REDACTION_PROBE_KEY: str = "RAG_FORGE_LLM_API_KEY"
type PlannedCheck = tuple[str, Callable[[], SelfTestCheck]]


def _guarded_check(sentence: str, probe: Callable[[], SelfTestCheck]) -> SelfTestCheck:
    try:
        return probe()
    except (
        OSError,
        ValueError,
        RuntimeError,
        LookupError,
        TypeError,
        ConfigInvalid,
        Cancelled,
        PackNotFoundError,
        CliUsageError,
    ) as error:
        return SelfTestCheck(
            sentence=sentence,
            passed=False,
            expected="the check runs to the end",
            actual=f"{type(error).__name__}: {error}",
        )


def _planned_checks(lab: CliLab) -> list[PlannedCheck]:
    return [
        (DEMO_STANDARD_SENTENCE, lambda: check_demo_standard(lab)),
        (REVIEW_CONFIRM_SENTENCE, lambda: check_review_plan_and_confirm(lab)),
        (QUERY_SENTENCE, lambda: check_query_hybrid_search(lab)),
        (INIT_SENTENCE, lambda: check_init_saves_and_hides_key(lab)),
        (DOCTOR_SENTENCE, lambda: check_doctor_seven_requirements(lab)),
        (HANDOFF_SENTENCE, lambda: check_handoff_terminal_enter(lab)),
        (INVALID_DEPTH_SENTENCE, lambda: check_invalid_depth_refused(lab)),
        (UNKNOWN_LANG_SENTENCE, lambda: check_unknown_language_refused(lab)),
    ]


def _log_redaction_probe(context: RuntimeContext) -> None:
    key = context.secret(REDACTION_PROBE_KEY)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "redaction_probe",
        {"name": REDACTION_PROBE_KEY, "value": key.get_secret_value() if key else None},
    )


def run_m16_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> ExitCode:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        _log_redaction_probe(context)
        lab = CliLab(context)
        checks: list[SelfTestCheck] = []
        for sentence, probe in _planned_checks(lab):
            check = _guarded_check(sentence, probe)
            context.logger.event(
                MODULE_ID,
                "INFO" if check.passed else "ERROR",
                "selftest_check",
                {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
            )
            checks.append(check)
        passed_count = sum(1 for check in checks if check.passed)
        context.logger.event(
            MODULE_ID, "INFO", "selftest_finished", {"passed": passed_count, "total": len(checks)}
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [check.model_dump(mode="json") for check in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
