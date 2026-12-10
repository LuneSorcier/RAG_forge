import json
from functools import partial
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m06_harvest_core.contracts import HarvestSettings
from m08_books_archives.fixtures_spec import resolve_fixtures_dir
from m08_books_archives.providers_open_library import MODULE_ID
from m08_books_archives.selftest.checks import (
    ARCHIVE_SENTENCE,
    DAMAGED_SENTENCE,
    OPEN_LIBRARY_SENTENCE,
    OUTAGE_SENTENCE,
    RUSSIAN_SENTENCE,
    SelfTestCheck,
    SelfTestLab,
    check_archive,
    check_archive_outage,
    check_damaged_open_library,
    check_open_library,
    check_russian_open_library,
    guarded_check,
)

SELFTEST_CONTACT_EMAIL: str = "selftest@rag-forge.local"


def _configure_selftest_harvest(context: RuntimeContext) -> None:
    current = context.section("harvest", HarvestSettings)
    updated = current.model_copy(update={"contact_email": SELFTEST_CONTACT_EMAIL})
    write_section(context, "harvest", updated)


def _execute_checks(lab: SelfTestLab) -> list[SelfTestCheck]:
    checks = [
        guarded_check(OPEN_LIBRARY_SENTENCE, partial(check_open_library, lab)),
        guarded_check(ARCHIVE_SENTENCE, partial(check_archive, lab)),
        guarded_check(OUTAGE_SENTENCE, partial(check_archive_outage, lab)),
        guarded_check(DAMAGED_SENTENCE, partial(check_damaged_open_library, lab)),
        guarded_check(RUSSIAN_SENTENCE, partial(check_russian_open_library, lab)),
    ]
    for check in checks:
        lab.context.logger.event(
            MODULE_ID,
            "INFO" if check.passed else "ERROR",
            "selftest_check",
            {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
        )
    return checks


def run_m08_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        _configure_selftest_harvest(context)
        lab = SelfTestLab(
            context=context,
            fixtures_dir=resolve_fixtures_dir(),
            work_dir=app_root / "m08_selftest_work",
        )
        checks = _execute_checks(lab)
        passed_count = sum(1 for item in checks if item.passed)
        context.logger.event(
            MODULE_ID, "INFO", "selftest_finished", {"passed": passed_count, "total": len(checks)}
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [item.model_dump(mode="json") for item in checks]
    report_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if passed_count == len(checks) else 1
