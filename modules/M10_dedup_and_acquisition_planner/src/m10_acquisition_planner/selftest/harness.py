import json
from collections.abc import Callable
from functools import partial
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m10_acquisition_planner.contracts import MODULE_ID
from m10_acquisition_planner.selftest.checks import SelfTestCheck, guarded_check
from m10_acquisition_planner.selftest.probes_plan import (
    DEDUP_SENTENCE,
    LOCATOR_SENTENCE,
    MERGED_LINKS_SENTENCE,
    QUICK_PLAN_SENTENCE,
    UNTICK_SENTENCE,
    check_deduplication,
    check_merged_links,
    check_open_access_lookup,
    check_quick_plan,
    check_untick_survives_reopen,
)
from m10_acquisition_planner.selftest.probes_ranking import (
    EMBEDDING_ONLY_SENTENCE,
    LANGUAGE_CAP_SENTENCE,
    MIN_SCORE_SENTENCE,
    PLANTED_SENTENCE,
    check_embedding_only,
    check_language_cap,
    check_min_score,
    check_planted_instruction,
)

type Probe = Callable[[RuntimeContext], SelfTestCheck]


def ordered_probes() -> tuple[tuple[str, Probe], ...]:
    return (
        (DEDUP_SENTENCE, check_deduplication),
        (MERGED_LINKS_SENTENCE, check_merged_links),
        (QUICK_PLAN_SENTENCE, check_quick_plan),
        (UNTICK_SENTENCE, check_untick_survives_reopen),
        (LOCATOR_SENTENCE, check_open_access_lookup),
        (EMBEDDING_ONLY_SENTENCE, check_embedding_only),
        (PLANTED_SENTENCE, check_planted_instruction),
        (MIN_SCORE_SENTENCE, check_min_score),
        (LANGUAGE_CAP_SENTENCE, check_language_cap),
    )


def execute_checks(context: RuntimeContext) -> tuple[SelfTestCheck, ...]:
    checks = tuple(
        guarded_check(sentence, partial(probe, context)) for sentence, probe in ordered_probes()
    )
    for check in checks:
        context.logger.event(
            MODULE_ID,
            "INFO" if check.passed else "ERROR",
            "selftest_check",
            {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
        )
    return checks


def run_m10_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        checks = execute_checks(context)
        passed_count = sum(1 for item in checks if item.passed)
        context.logger.event(
            MODULE_ID, "INFO", "selftest_finished", {"passed": passed_count, "total": len(checks)}
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [item.model_dump(mode="json") for item in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
