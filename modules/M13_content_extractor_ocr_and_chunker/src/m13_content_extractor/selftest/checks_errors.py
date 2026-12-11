import shutil

from m02_runtime.api import write_section
from m02_runtime.contracts import CanonicalSourceId
from m13_content_extractor.contracts import ExtractionRequest, ExtractionSettings
from m13_content_extractor.process_runner import extract_in_child_process as extract
from m13_content_extractor.selftest.checks_pdf import (
    SelfTestCheck,
    SelfTestLab,
    approx_token_counter,
)

S_LOGIN_PDF: str = "Login page saved as .pdf: rejected as a web error page, 0 text pieces"
S_RANDOM_BYTES: str = "File of random bytes: rejected as corrupt"
S_TRUNCATED_PDF: str = "PDF cut off halfway: rejected as corrupt"
S_EMPTY_PDF: str = "Empty 2-page PDF: rejected as empty"
S_SLOW_FILE: str = (
    "Deliberately slow file: stopped after 2 seconds (test setting), "
    "rejected as too slow, and the file could be deleted at once"
)
S_OVERSIZED_EPUB: str = "EPUB that unpacks to more than the size limit: rejected as too large"


def check_login_pdf(lab: SelfTestLab) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:11"),
            file_path=lab.fixtures_dir / "11_login_page_as.pdf",
            declared_content_type="application/pdf",
            source_title="Login Page",
            source_kind="academic_paper",
        ),
        approx_token_counter,
    )
    passed = (
        not out.verdict.passed
        and out.verdict.verdict_code == "REJECTED_HTML_ERROR_PAGE"
        and len(out.chunks) == 0
    )
    return SelfTestCheck(
        sentence=S_LOGIN_PDF,
        passed=passed,
        expected="REJECTED_HTML_ERROR_PAGE, 0 chunks",
        actual=f"{out.verdict.verdict_code}, chunks={len(out.chunks)}",
    )


def check_random_bytes(lab: SelfTestLab) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:12"),
            file_path=lab.fixtures_dir / "12_random_bytes.bin",
            source_title="Random Bytes",
            source_kind="web_page",
        ),
        approx_token_counter,
    )
    return SelfTestCheck(
        sentence=S_RANDOM_BYTES,
        passed=not out.verdict.passed and out.verdict.verdict_code == "REJECTED_CORRUPT_FILE",
        expected="REJECTED_CORRUPT_FILE",
        actual=out.verdict.verdict_code,
    )


def check_truncated_pdf(lab: SelfTestLab) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:13"),
            file_path=lab.fixtures_dir / "13_truncated.pdf",
            source_title="Truncated PDF",
            source_kind="academic_paper",
        ),
        approx_token_counter,
    )
    return SelfTestCheck(
        sentence=S_TRUNCATED_PDF,
        passed=not out.verdict.passed and out.verdict.verdict_code == "REJECTED_CORRUPT_FILE",
        expected="REJECTED_CORRUPT_FILE",
        actual=out.verdict.verdict_code,
    )


def check_empty_pdf(lab: SelfTestLab) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:14"),
            file_path=lab.fixtures_dir / "14_empty_2page.pdf",
            source_title="Empty PDF",
            source_kind="academic_paper",
        ),
        approx_token_counter,
    )
    return SelfTestCheck(
        sentence=S_EMPTY_PDF,
        passed=(
            not out.verdict.passed
            and out.verdict.verdict_code == "REJECTED_EMPTY_OR_STUB"
            and out.verdict.page_count == 2
        ),
        expected="REJECTED_EMPTY_OR_STUB (2 pages)",
        actual=f"{out.verdict.verdict_code}, pages={out.verdict.page_count}",
    )


def check_slow_file(lab: SelfTestLab) -> SelfTestCheck:
    lab.work_dir.mkdir(parents=True, exist_ok=True)
    work_copy = lab.work_dir / "slow_copy.pdf"
    shutil.copy2(lab.fixtures_dir / "15_slow_scanned_multipage.pdf", work_copy)
    original = lab.context.section("extraction", ExtractionSettings)
    write_section(lab.context, "extraction", original.model_copy(update={"timeout_seconds": 2.0}))
    try:
        out = extract(
            lab.context,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("selftest:15"),
                file_path=work_copy,
                source_title="Slow PDF",
                source_kind="academic_paper",
            ),
            approx_token_counter,
        )
    finally:
        write_section(lab.context, "extraction", original)
    deleted = False
    try:
        work_copy.unlink()
        deleted = not work_copy.exists()
    except OSError:
        deleted = False
    passed = (
        not out.verdict.passed
        and out.verdict.verdict_code == "REJECTED_EXTRACTION_TIMEOUT"
        and deleted
    )
    return SelfTestCheck(
        sentence=S_SLOW_FILE,
        passed=passed,
        expected="REJECTED_EXTRACTION_TIMEOUT and immediate delete",
        actual=f"{out.verdict.verdict_code}, deleted={deleted}",
    )


def check_oversized_epub(lab: SelfTestLab) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:16"),
            file_path=lab.fixtures_dir / "16_oversized_epub.epub",
            source_title="Oversized EPUB",
            source_kind="book",
        ),
        approx_token_counter,
    )
    return SelfTestCheck(
        sentence=S_OVERSIZED_EPUB,
        passed=not out.verdict.passed and out.verdict.verdict_code == "REJECTED_TOO_LARGE",
        expected="REJECTED_TOO_LARGE",
        actual=out.verdict.verdict_code,
    )
