import json
from dataclasses import dataclass
from pathlib import Path

from m02_runtime.contracts import SUPPORTED_LANGUAGES, LanguageCode
from m13_content_extractor.contracts import DetectedFormat, ExtractionSettings, VerdictCode
from m13_content_extractor.epub_extract import extract_epub
from m13_content_extractor.format_detect import FormatProbe, detect_format_and_precheck
from m13_content_extractor.html_extract import extract_web_html, is_academic_paywall_stub
from m13_content_extractor.markdown_sections import (
    DocumentSection,
    PageSpan,
    count_extracted_chars,
    parse_markdown_sections,
    virtual_page_count,
)
from m13_content_extractor.pdf_extract import PdfExtractResult, extract_pdf


@dataclass(frozen=True)
class WorkerPayload:
    passed: bool
    verdict_code: VerdictCode
    detected_format: DetectedFormat
    page_count: int
    ocr_page_count: int
    extracted_char_count: int
    detail: str | None
    full_markdown: str | None
    linked_documents: tuple[str, ...]
    sections: tuple[DocumentSection, ...]


def _parse_language_hint(raw_hint: object) -> LanguageCode | None:
    if not isinstance(raw_hint, str):
        return None
    mapping: dict[str, LanguageCode] = {code: code for code in SUPPORTED_LANGUAGES}
    return mapping.get(raw_hint)


def _serialize_sections(sections: tuple[DocumentSection, ...]) -> list[dict[str, object]]:
    return [
        {
            "heading_path": list(sec.heading_path),
            "spans": [{"page_number": sp.page_number, "text": sp.text} for sp in sec.spans],
        }
        for sec in sections
    ]


def _write_worker_result(result_path: Path, payload: WorkerPayload) -> None:
    data: dict[str, object] = {
        "passed": payload.passed,
        "verdict_code": payload.verdict_code,
        "detected_format": payload.detected_format,
        "page_count": payload.page_count,
        "ocr_page_count": payload.ocr_page_count,
        "extracted_char_count": payload.extracted_char_count,
        "detail": payload.detail,
        "full_markdown": payload.full_markdown,
        "linked_documents": list(payload.linked_documents),
        "sections": _serialize_sections(payload.sections),
    }
    result_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _rejected_payload(
    verdict_code: VerdictCode,
    detected_format: DetectedFormat,
    page_count: int,
    detail: str | None,
    linked_documents: tuple[str, ...] = (),
) -> WorkerPayload:
    return WorkerPayload(
        passed=False,
        verdict_code=verdict_code,
        detected_format=detected_format,
        page_count=page_count,
        ocr_page_count=0,
        extracted_char_count=0,
        detail=detail,
        full_markdown=None,
        linked_documents=linked_documents,
        sections=(),
    )


def _empty_text_payload(
    detected_format: DetectedFormat,
    page_count: int,
    char_count: int,
    linked_documents: tuple[str, ...],
) -> WorkerPayload:
    detail = (
        "no readable text (the page may need JavaScript)"
        if detected_format == "html"
        else "extracted text below minimum character density"
    )
    return WorkerPayload(
        passed=False,
        verdict_code="REJECTED_EMPTY_OR_STUB",
        detected_format=detected_format,
        page_count=page_count,
        ocr_page_count=0,
        extracted_char_count=char_count,
        detail=detail,
        full_markdown=None,
        linked_documents=linked_documents,
        sections=(),
    )


def _finalize_text_payload(
    detected_format: DetectedFormat,
    full_markdown: str,
    sections: tuple[DocumentSection, ...],
    settings: ExtractionSettings,
    linked_documents: tuple[str, ...] = (),
) -> WorkerPayload:
    char_count = count_extracted_chars(full_markdown)
    page_count = virtual_page_count(char_count)
    if page_count > settings.max_pages:
        return _rejected_payload(
            "REJECTED_TOO_LARGE",
            detected_format,
            page_count,
            f"Document has {page_count} virtual pages, exceeding limit {settings.max_pages}",
        )
    if page_count == 0 or char_count < settings.min_chars_per_page * page_count:
        return _empty_text_payload(detected_format, page_count, char_count, linked_documents)
    return WorkerPayload(
        passed=True,
        verdict_code="VALID_EMBEDDED_TEXT",
        detected_format=detected_format,
        page_count=page_count,
        ocr_page_count=0,
        extracted_char_count=char_count,
        detail=None,
        full_markdown=full_markdown,
        linked_documents=linked_documents,
        sections=sections,
    )


def _build_pdf_verdict(res: PdfExtractResult, settings: ExtractionSettings) -> WorkerPayload:
    char_count = count_extracted_chars(res.full_markdown)
    avg_chars = char_count / res.page_count if res.page_count > 0 else 0.0
    if res.page_count == 0 or avg_chars < settings.min_chars_per_page:
        detail = (
            f"no text recognition model for the {res.missing_script} writing system"
            if res.missing_script is not None
            else "extracted text below minimum character density"
        )
        return WorkerPayload(
            passed=False,
            verdict_code="REJECTED_EMPTY_OR_STUB",
            detected_format="pdf",
            page_count=res.page_count,
            ocr_page_count=res.ocr_page_count,
            extracted_char_count=char_count,
            detail=detail,
            full_markdown=None,
            linked_documents=(),
            sections=(),
        )
    verdict: VerdictCode = "VALID_OCR_TEXT" if res.ocr_page_count > 0 else "VALID_EMBEDDED_TEXT"
    return WorkerPayload(
        passed=True,
        verdict_code=verdict,
        detected_format="pdf",
        page_count=res.page_count,
        ocr_page_count=res.ocr_page_count,
        extracted_char_count=char_count,
        detail=None,
        full_markdown=res.full_markdown,
        linked_documents=(),
        sections=res.sections,
    )


def _handle_pdf(
    file_path: Path,
    models_dir: Path,
    settings: ExtractionSettings,
    language_hint: LanguageCode | None,
    *,
    hint_from_record: bool,
) -> WorkerPayload:
    res = extract_pdf(
        file_path=file_path,
        models_dir=models_dir,
        settings=settings,
        language_hint=language_hint,
        hint_from_record=hint_from_record,
    )
    if res.rejection_code is not None:
        return _rejected_payload(res.rejection_code, "pdf", res.page_count, res.detail)
    return _build_pdf_verdict(res, settings)


def _opt_str(job: dict[str, object], key: str) -> str | None:
    raw = job.get(key)
    return str(raw) if isinstance(raw, str) else None


def _handle_epub(file_path: Path, settings: ExtractionSettings) -> WorkerPayload:
    epub_res = extract_epub(file_path, settings.max_unpacked_bytes)
    if epub_res.rejection_code is not None:
        return _rejected_payload(epub_res.rejection_code, "epub", 0, epub_res.detail)
    sections = parse_markdown_sections(epub_res.markdown_text)
    return _finalize_text_payload("epub", epub_res.markdown_text, sections, settings)


def _handle_html(
    html_text: str,
    source_url: str | None,
    settings: ExtractionSettings,
    source_kind: str | None,
) -> WorkerPayload:
    md, linked = extract_web_html(html_text, source_url, settings.max_linked_documents)
    if source_kind == "academic_paper" and is_academic_paywall_stub(html_text, md):
        return _rejected_payload(
            "REJECTED_HTML_ERROR_PAGE",
            "html",
            0,
            "Publisher paywall stub detected for academic paper HTML",
            linked,
        )
    return _finalize_text_payload("html", md, parse_markdown_sections(md), settings, linked)


def _dispatch_text_format(
    probe: FormatProbe,
    file_path: Path,
    source_url: str | None,
    settings: ExtractionSettings,
    source_kind: str | None = None,
) -> WorkerPayload:
    text = file_path.read_text(encoding=probe.detected_encoding or "utf-8")
    if probe.detected_format == "html":
        return _handle_html(text, source_url, settings, source_kind)
    if probe.detected_format == "markdown":
        return _finalize_text_payload("markdown", text, parse_markdown_sections(text), settings)
    plain_sections = (DocumentSection(heading_path=(), spans=(PageSpan(None, text),)),)
    return _finalize_text_payload("text", text, plain_sections, settings)


def _run_extraction(job: dict[str, object]) -> WorkerPayload:
    file_path = Path(str(job["file_path"]))
    models_dir = Path(str(job["models_dir"]))
    settings = ExtractionSettings.model_validate(job["settings"])
    declared_ctype = _opt_str(job, "declared_content_type")
    source_url = _opt_str(job, "source_url")
    requested_url = _opt_str(job, "requested_url")
    source_kind = _opt_str(job, "source_kind")
    language_hint = _parse_language_hint(job.get("language_hint"))
    probe = detect_format_and_precheck(file_path, declared_ctype, requested_url, language_hint)
    if probe.rejection_code is not None:
        return _rejected_payload(probe.rejection_code, probe.detected_format, 0, probe.detail)
    if probe.detected_format == "pdf":
        return _handle_pdf(
            file_path,
            models_dir,
            settings,
            language_hint,
            hint_from_record=bool(job.get("hint_from_record", False)),
        )
    if probe.detected_format == "epub":
        return _handle_epub(file_path, settings)
    return _dispatch_text_format(probe, file_path, source_url, settings, source_kind)


def run_extraction_worker(job_json_path: str, result_json_path: str) -> None:
    job = json.loads(Path(job_json_path).read_text(encoding="utf-8"))
    try:
        payload = _run_extraction(job)
    except (OSError, ValueError, RuntimeError) as exc:
        payload = _rejected_payload("REJECTED_CORRUPT_FILE", "unknown", 0, str(exc))
    _write_worker_result(Path(result_json_path), payload)
