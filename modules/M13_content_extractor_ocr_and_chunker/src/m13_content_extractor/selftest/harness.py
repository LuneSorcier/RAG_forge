import json
import shutil
from functools import partial
from pathlib import Path

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m13_content_extractor.contracts import MODULE_ID, ExtractionOutcome
from m13_content_extractor.selftest.checks_docs import (
    S_ALL_CHUNKS,
    S_EPUB,
    S_JA_TEXT,
    S_MARKDOWN,
    S_PLAIN_TEXT,
    S_WEB,
    check_all_chunks,
    check_epub,
    check_japanese_text,
    check_markdown_file,
    check_plain_text,
    check_web_page,
)
from m13_content_extractor.selftest.checks_errors import (
    S_EMPTY_PDF,
    S_LOGIN_PDF,
    S_OVERSIZED_EPUB,
    S_RANDOM_BYTES,
    S_SLOW_FILE,
    S_TRUNCATED_PDF,
    check_empty_pdf,
    check_login_pdf,
    check_oversized_epub,
    check_random_bytes,
    check_slow_file,
    check_truncated_pdf,
)
from m13_content_extractor.selftest.checks_pdf import (
    S_CLEAN_PDF,
    S_NO_MODEL,
    S_OCR_PT,
    S_OCR_RU,
    S_OCR_ZH,
    SelfTestCheck,
    SelfTestLab,
    check_clean_pdf,
    check_no_model,
    check_ocr_pt,
    check_ocr_ru,
    check_ocr_zh,
    guarded_check,
)


def _resolve_fixtures_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "tests" / "fixtures"


def _run_all_checks(lab: SelfTestLab) -> list[SelfTestCheck]:
    outcomes: list[tuple[str, ExtractionOutcome]] = []
    probes = [
        (S_CLEAN_PDF, partial(check_clean_pdf, lab, outcomes)),
        (S_OCR_PT, partial(check_ocr_pt, lab, outcomes)),
        (S_OCR_RU, partial(check_ocr_ru, lab, outcomes)),
        (S_OCR_ZH, partial(check_ocr_zh, lab, outcomes)),
        (S_NO_MODEL, partial(check_no_model, lab)),
        (S_EPUB, partial(check_epub, lab, outcomes)),
        (S_WEB, partial(check_web_page, lab, outcomes)),
        (S_JA_TEXT, partial(check_japanese_text, lab, outcomes)),
        (S_MARKDOWN, partial(check_markdown_file, lab, outcomes)),
        (S_PLAIN_TEXT, partial(check_plain_text, lab, outcomes)),
        (S_LOGIN_PDF, partial(check_login_pdf, lab)),
        (S_RANDOM_BYTES, partial(check_random_bytes, lab)),
        (S_TRUNCATED_PDF, partial(check_truncated_pdf, lab)),
        (S_EMPTY_PDF, partial(check_empty_pdf, lab)),
        (S_SLOW_FILE, partial(check_slow_file, lab)),
        (S_OVERSIZED_EPUB, partial(check_oversized_epub, lab)),
        (S_ALL_CHUNKS, partial(check_all_chunks, outcomes)),
    ]
    checks = [guarded_check(sentence, probe) for sentence, probe in probes]
    for check in checks:
        lab.context.logger.event(
            MODULE_ID,
            "INFO" if check.passed else "ERROR",
            "selftest_check",
            {"sentence": check.sentence, "passed": check.passed, "actual": check.actual},
        )
    return checks


def run_m13_selftest(app_root: Path, cache_root: Path | None, report_path: Path) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    work_dir = app_root / "m13_selftest_work"
    with open_runtime(request) as context:
        context.logger.event(MODULE_ID, "INFO", "selftest_started", {})
        lab = SelfTestLab(
            context=context,
            fixtures_dir=_resolve_fixtures_dir(),
            work_dir=work_dir,
        )
        try:
            checks = _run_all_checks(lab)
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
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
