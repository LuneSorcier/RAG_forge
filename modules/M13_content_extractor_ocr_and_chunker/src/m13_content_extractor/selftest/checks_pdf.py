from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import (
    Cancelled,
    CanonicalSourceId,
    ConfigInvalid,
    RuntimeOpenRequest,
)
from m13_content_extractor.contracts import ExtractionOutcome, ExtractionRequest
from m13_content_extractor.process_runner import extract_in_child_process as extract

S_CLEAN_PDF: str = "Clean PDF: accepted, text read directly, 3 pages, its 3 chapter headings kept"
S_OCR_PT: str = (
    "Scanned Portuguese page: accepted after text recognition (OCR); "
    '"ação" and "informação" read correctly'
)
S_OCR_RU: str = (
    "Scanned Russian page: accepted after text recognition with the Cyrillic model; "
    '"информация" read correctly'
)
S_OCR_ZH: str = (
    "Scanned Chinese page: accepted after text recognition with the Chinese model; "
    '"信息检索" read correctly'
)
S_NO_MODEL: str = (
    "Scanned page in a writing system with no installed recognition model (test setting): "
    "rejected as empty, with a reason naming the writing system"
)


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Check text without the [PASS] prefix, in golden order")
    passed: bool = Field(description="True when the observed behaviour matched the expectation")
    expected: str | None = Field(default=None, description="What a passing run shows")
    actual: str | None = Field(default=None, description="What this run showed")


@dataclass(frozen=True)
class SelfTestLab:
    context: RuntimeContext
    fixtures_dir: Path
    work_dir: Path


def approx_token_counter(text: str) -> int:
    return max(1, len(text))


def guarded_check(sentence: str, probe: Callable[[], SelfTestCheck]) -> SelfTestCheck:
    try:
        return probe()
    except (OSError, ValueError, RuntimeError, ConfigInvalid, Cancelled) as error:
        return SelfTestCheck(
            sentence=sentence,
            passed=False,
            expected="the check runs to the end",
            actual=f"{type(error).__name__}: {error}",
        )


def check_clean_pdf(
    lab: SelfTestLab,
    outcomes: list[tuple[str, ExtractionOutcome]],
) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:01"),
            file_path=lab.fixtures_dir / "01_clean_3page.pdf",
            source_title="Clean PDF",
            source_kind="academic_paper",
        ),
        approx_token_counter,
    )
    outcomes.append(("clean_pdf", out))
    headings = {h for ch in out.chunks for h in ch.heading_path}
    passed = (
        out.verdict.passed
        and out.verdict.verdict_code == "VALID_EMBEDDED_TEXT"
        and out.verdict.page_count == 3
        and out.verdict.ocr_page_count == 0
        and len(headings) >= 3
    )
    return SelfTestCheck(
        sentence=S_CLEAN_PDF,
        passed=passed,
        expected="VALID_EMBEDDED_TEXT, 3 pages, 3 headings",
        actual=(
            f"{out.verdict.verdict_code}, pages={out.verdict.page_count}, headings={len(headings)}"
        ),
    )


def check_ocr_pt(
    lab: SelfTestLab,
    outcomes: list[tuple[str, ExtractionOutcome]],
) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:02"),
            file_path=lab.fixtures_dir / "02_scanned_portuguese.pdf",
            source_title="Scanned PT",
            source_kind="academic_paper",
            language_hint="pt",
            hint_from_record=True,
        ),
        approx_token_counter,
    )
    outcomes.append(("scanned_pdf", out))
    md = out.full_markdown or ""
    has_words = "ação" in md and "informação" in md
    passed = out.verdict.passed and out.verdict.verdict_code == "VALID_OCR_TEXT" and has_words
    return SelfTestCheck(
        sentence=S_OCR_PT,
        passed=passed,
        expected="VALID_OCR_TEXT with ação and informação",
        actual=f"{out.verdict.verdict_code}, has_words={has_words}",
    )


def check_ocr_ru(
    lab: SelfTestLab,
    outcomes: list[tuple[str, ExtractionOutcome]],
) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:03"),
            file_path=lab.fixtures_dir / "03_scanned_russian.pdf",
            source_title="Scanned RU",
            source_kind="academic_paper",
            language_hint="ru",
            hint_from_record=True,
        ),
        approx_token_counter,
    )
    outcomes.append(("scanned_pdf", out))
    md = out.full_markdown or ""
    passed = (
        out.verdict.passed and out.verdict.verdict_code == "VALID_OCR_TEXT" and "информация" in md
    )
    return SelfTestCheck(
        sentence=S_OCR_RU,
        passed=passed,
        expected="VALID_OCR_TEXT with информация",
        actual=f"{out.verdict.verdict_code}, has_word={'информация' in md}",
    )


def check_ocr_zh(
    lab: SelfTestLab,
    outcomes: list[tuple[str, ExtractionOutcome]],
) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:04"),
            file_path=lab.fixtures_dir / "04_scanned_chinese.pdf",
            source_title="Scanned ZH",
            source_kind="academic_paper",
            language_hint="zh",
            hint_from_record=True,
        ),
        approx_token_counter,
    )
    outcomes.append(("scanned_pdf", out))
    md = out.full_markdown or ""
    passed = (
        out.verdict.passed and out.verdict.verdict_code == "VALID_OCR_TEXT" and "信息检索" in md
    )
    return SelfTestCheck(
        sentence=S_OCR_ZH,
        passed=passed,
        expected="VALID_OCR_TEXT with 信息检索",
        actual=f"{out.verdict.verdict_code}, has_word={'信息检索' in md}",
    )


def check_no_model(lab: SelfTestLab) -> SelfTestCheck:
    empty_cache = lab.work_dir / "empty_ocr_cache"
    empty_cache.mkdir(parents=True, exist_ok=True)
    req = RuntimeOpenRequest(
        repo_root=lab.context.paths.repo_root,
        process_kind="selftest",
        cache_root=empty_cache,
    )
    with open_runtime(req) as empty_ctx:
        out = extract(
            empty_ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("selftest:05"),
                file_path=lab.fixtures_dir / "05_scanned_no_model.pdf",
                source_title="No Model",
                source_kind="academic_paper",
                language_hint="el",
                hint_from_record=True,
            ),
            approx_token_counter,
        )
    detail = out.verdict.detail or ""
    passed = (
        not out.verdict.passed
        and out.verdict.verdict_code == "REJECTED_EMPTY_OR_STUB"
        and "greek" in detail.lower()
    )
    return SelfTestCheck(
        sentence=S_NO_MODEL,
        passed=passed,
        expected="REJECTED_EMPTY_OR_STUB naming greek",
        actual=f"{out.verdict.verdict_code}: {detail}",
    )
