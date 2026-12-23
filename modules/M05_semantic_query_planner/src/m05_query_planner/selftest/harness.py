import json
from collections.abc import Callable
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m05_query_planner.contracts import MODULE_ID
from m05_query_planner.selftest.checks import (
    DROPPED_LANGUAGE_SENTENCE,
    EMPTY_PROMPT_SENTENCE,
    FINGERPRINT_SENTENCE,
    JAPANESE_REPAIR_SENTENCE,
    QUERY_SHAPE_SENTENCE,
    QUICK_BUDGET_SENTENCE,
    RUSSIAN_FALLBACK_SENTENCE,
    STANDARD_LANGUAGES_SENTENCE,
    SelfTestCheck,
    check_deterministic_fingerprint,
    check_empty_prompt_refused,
    check_japanese_repair,
    check_query_shapes_and_uniqueness,
    check_quick_budgets,
    check_russian_fallback,
    check_standard_twelve_languages,
    check_unrepaired_language_dropped,
    guarded_check,
)


def _planned_checks(context: RuntimeContext) -> list[tuple[str, Callable[[], SelfTestCheck]]]:
    return [
        (QUICK_BUDGET_SENTENCE, lambda: check_quick_budgets(context)),
        (STANDARD_LANGUAGES_SENTENCE, lambda: check_standard_twelve_languages(context)),
        (QUERY_SHAPE_SENTENCE, lambda: check_query_shapes_and_uniqueness(context)),
        (JAPANESE_REPAIR_SENTENCE, lambda: check_japanese_repair(context)),
        (DROPPED_LANGUAGE_SENTENCE, lambda: check_unrepaired_language_dropped(context)),
        (RUSSIAN_FALLBACK_SENTENCE, lambda: check_russian_fallback(context)),
        (FINGERPRINT_SENTENCE, lambda: check_deterministic_fingerprint(context)),
        (EMPTY_PROMPT_SENTENCE, lambda: check_empty_prompt_refused(context)),
    ]


def _run_checks(context: RuntimeContext) -> list[SelfTestCheck]:
    checks: list[SelfTestCheck] = []
    for sentence, probe in _planned_checks(context):
        check = guarded_check(sentence, probe)
        context.logger.event(
            MODULE_ID,
            "INFO" if check.passed else "ERROR",
            "selftest_check",
            {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
        )
        checks.append(check)
    return checks


def run_m05_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        checks = _run_checks(context)
        passed_count = sum(1 for check in checks if check.passed)
        context.logger.event(
            MODULE_ID,
            "INFO",
            "selftest_finished",
            {"passed": passed_count, "total": len(checks)},
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [check.model_dump(mode="json") for check in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
