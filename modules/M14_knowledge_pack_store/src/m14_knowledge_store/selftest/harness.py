import json
import shutil
from collections.abc import Callable
from functools import partial
from pathlib import Path

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m14_knowledge_store.contracts import MODULE_ID
from m14_knowledge_store.selftest.checks_crash import (
    S_CONCURRENT,
    S_CRASH,
    check_concurrent,
    check_crash,
)
from m14_knowledge_store.selftest.checks_scripts import (
    S_ARABIC,
    S_UNSPACED,
    check_arabic,
    check_unspaced,
)
from m14_knowledge_store.selftest.checks_search import (
    S_ACCENTS,
    S_HYBRID,
    S_MOVED,
    S_OTHER_MODEL,
    S_PUNCTUATION,
    check_accents,
    check_hybrid,
    check_moved,
    check_other_model,
    check_punctuation,
)
from m14_knowledge_store.selftest.checks_store import (
    S_CAPABILITIES,
    S_FRONT_MATTER,
    S_REDACTION,
    S_SAMPLE,
    S_SINGLE_FILE,
    check_capabilities,
    check_front_matter,
    check_redaction,
    check_sample,
    check_single_file,
)
from m14_knowledge_store.selftest.lab import SelfTestCheck, SelfTestLab, guarded_check


def _planned_checks(lab: SelfTestLab) -> list[tuple[str, Callable[[], SelfTestCheck]]]:
    return [
        (S_CAPABILITIES, check_capabilities),
        (S_SAMPLE, partial(check_sample, lab)),
        (S_HYBRID, partial(check_hybrid, lab)),
        (S_ACCENTS, partial(check_accents, lab)),
        (S_PUNCTUATION, partial(check_punctuation, lab)),
        (S_MOVED, partial(check_moved, lab)),
        (S_CRASH, partial(check_crash, lab)),
        (S_SINGLE_FILE, partial(check_single_file, lab)),
        (S_OTHER_MODEL, partial(check_other_model, lab)),
        (S_CONCURRENT, partial(check_concurrent, lab)),
        (S_FRONT_MATTER, partial(check_front_matter, lab)),
        (S_REDACTION, partial(check_redaction, lab)),
        (S_UNSPACED, partial(check_unspaced, lab)),
        (S_ARABIC, partial(check_arabic, lab)),
    ]


def _run_checks(lab: SelfTestLab) -> list[SelfTestCheck]:
    checks: list[SelfTestCheck] = []
    for sentence, probe in _planned_checks(lab):
        check = guarded_check(sentence, probe)
        lab.context.logger.event(
            MODULE_ID,
            "INFO" if check.passed else "ERROR",
            "selftest_check",
            {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
        )
        checks.append(check)
    return checks


def run_m14_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    work_dir = app_root / "m14_selftest_work"
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        lab = SelfTestLab(context=context, app_root=app_root, work_dir=work_dir)
        try:
            checks = _run_checks(lab)
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
        passed_count = sum(1 for check in checks if check.passed)
        context.logger.event(
            MODULE_ID, "INFO", "selftest_finished", {"passed": passed_count, "total": len(checks)}
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [check.model_dump(mode="json") for check in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
