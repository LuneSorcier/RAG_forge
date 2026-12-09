import json
from collections.abc import Callable
from pathlib import Path

from m02_runtime.context import RuntimeContext
from m02_runtime.contracts import RuntimeOpenRequest
from m02_runtime.selftest.config_checks import (
    REFUSAL_SENTENCE,
    SECRET_SENTENCE,
    check_secret_round_trip,
    check_wrong_setting_refused,
)
from m02_runtime.selftest.log_checks import TWO_PROGRAMS_SENTENCE, check_two_programs_log_separately
from m02_runtime.selftest.path_checks import (
    COPY_SENTENCE,
    INSIDE_SENTENCE,
    check_paths_follow_copy,
    check_paths_inside_app,
)
from m02_runtime.selftest.report import SelfTestCheck, guarded_check
from m02_runtime.selftest.text_checks import (
    DEPTH_SENTENCE,
    HAN_SLUG_SENTENCE,
    LATIN_SLUG_SENTENCE,
    SCRIPT_SENTENCE,
    check_depth_profiles,
    check_han_slug,
    check_latin_slug,
    check_writing_systems,
)
from m02_runtime.session import open_runtime

WORK_FOLDER: str = "m02_cases"
REDACTION_PROBE_KEY: str = "RAG_FORGE_LLM_API_KEY"


def _planned_checks(
    context: RuntimeContext, work_dir: Path
) -> list[tuple[str, Callable[[], SelfTestCheck]]]:
    app_root = context.paths.repo_root
    return [
        (INSIDE_SENTENCE, lambda: check_paths_inside_app(app_root)),
        (COPY_SENTENCE, lambda: check_paths_follow_copy(app_root, work_dir)),
        (DEPTH_SENTENCE, check_depth_profiles),
        (REFUSAL_SENTENCE, lambda: check_wrong_setting_refused(context, work_dir)),
        (SECRET_SENTENCE, lambda: check_secret_round_trip(context)),
        (TWO_PROGRAMS_SENTENCE, lambda: check_two_programs_log_separately(work_dir)),
        (LATIN_SLUG_SENTENCE, check_latin_slug),
        (HAN_SLUG_SENTENCE, check_han_slug),
        (SCRIPT_SENTENCE, check_writing_systems),
    ]


def _log_redaction_probe(context: RuntimeContext) -> None:
    key = context.secret(REDACTION_PROBE_KEY)
    context.logger.event(
        "M02",
        "INFO",
        "redaction_probe",
        {"name": REDACTION_PROBE_KEY, "value": key.get_secret_value() if key else None},
    )


def _run_checks(context: RuntimeContext) -> list[SelfTestCheck]:
    work_dir = context.paths.repo_root / WORK_FOLDER
    work_dir.mkdir(parents=True, exist_ok=True)
    checks: list[SelfTestCheck] = []
    for sentence, probe in _planned_checks(context, work_dir):
        check = guarded_check(sentence, probe)
        context.logger.event(
            "M02",
            "INFO" if check.passed else "ERROR",
            "selftest_check",
            {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
        )
        checks.append(check)
    return checks


def run_m02_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event("M02", "INFO", "selftest_started", {})
        checks = _run_checks(context)
        _log_redaction_probe(context)
        passed_count = sum(1 for check in checks if check.passed)
        context.logger.event(
            "M02", "INFO", "selftest_finished", {"passed": passed_count, "total": len(checks)}
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [check.model_dump(mode="json") for check in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
