import io
from dataclasses import dataclass
from pathlib import Path

import pypdfium2

from m02_runtime.contracts import LanguageCode, ScriptName
from m13_content_extractor.contracts import ExtractionSettings, VerdictCode
from m13_content_extractor.markdown_sections import (
    DocumentSection,
    PageSpan,
    count_extracted_chars,
)
from m13_content_extractor.ocr_engine import OcrPageRunner, OcrSession

OCR_RENDER_SCALE: float = 2.78
REPLACEMENT_CHAR: str = "\ufffd"
GARBLED_CMAP_MAX_RATIO: float = 0.20


@dataclass(frozen=True)
class PdfExtractResult:
    full_markdown: str
    sections: tuple[DocumentSection, ...]
    page_count: int
    ocr_page_count: int
    missing_script: ScriptName | None = None
    rejection_code: VerdictCode | None = None
    detail: str | None = None


def _build_toc_map(doc: pypdfium2.PdfDocument) -> dict[int, list[tuple[int, str]]]:
    toc_map: dict[int, list[tuple[int, str]]] = {}
    for item in doc.get_toc():
        dest = item.get_dest()
        page_index = dest.get_index() if dest is not None else None
        title = item.get_title().strip()
        level = max(1, item.level + 1)
        if page_index is not None and page_index >= 0 and title:
            toc_map.setdefault(page_index, []).append((level, title))
    return toc_map


def _advance_heading_stack(
    stack: list[tuple[int, str]],
    entries: list[tuple[int, str]],
) -> tuple[str, ...]:
    for level, title in entries:
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
    return tuple(item[1] for item in stack)


def _has_garbled_cmap(text: str) -> bool:
    non_ws = [char for char in text if not char.isspace()]
    if not non_ws:
        return False
    garbled_count = sum(1 for char in non_ws if char == REPLACEMENT_CHAR)
    return (garbled_count / len(non_ws)) > GARBLED_CMAP_MAX_RATIO


def _render_page_png(page: pypdfium2.PdfPage) -> bytes:
    bitmap = page.render(scale=OCR_RENDER_SCALE)
    try:
        buf = io.BytesIO()
        bitmap.to_pil().save(buf, "PNG")
        return buf.getvalue()
    finally:
        bitmap.close()


def _prefer_ocr_text(embedded: str, recognized: str, *, garbled: bool) -> bool:
    recognized_chars = count_extracted_chars(recognized)
    if garbled:
        return recognized_chars > 0 and not _has_garbled_cmap(recognized)
    return recognized_chars > count_extracted_chars(embedded)


def _extract_page_text(
    page: pypdfium2.PdfPage,
    ocr_min_page_chars: int,
    ocr_runner: OcrPageRunner,
) -> tuple[str, bool]:
    textpage = page.get_textpage()
    try:
        embedded = textpage.get_text_bounded().strip()
    finally:
        textpage.close()
    garbled = _has_garbled_cmap(embedded)
    needs_ocr = garbled or count_extracted_chars(embedded) < ocr_min_page_chars
    if not needs_ocr or not ocr_runner.can_run():
        return (embedded, False)
    recognized = ocr_runner.read_page(_render_page_png(page)).strip()
    if _prefer_ocr_text(embedded, recognized, garbled=garbled):
        return (recognized, True)
    return (embedded, False)


def _append_page_to_sections(
    grouped: list[tuple[tuple[str, ...], list[PageSpan]]],
    heading_path: tuple[str, ...],
    page_num: int,
    text: str,
) -> None:
    if not text:
        return
    if grouped and grouped[-1][0] == heading_path:
        grouped[-1][1].append(PageSpan(page_number=page_num, text=text))
    else:
        grouped.append((heading_path, [PageSpan(page_number=page_num, text=text)]))


def _build_pdf_markdown(sections: tuple[DocumentSection, ...]) -> str:
    parts: list[str] = []
    for section in sections:
        if section.heading_path:
            level = min(6, len(section.heading_path))
            parts.append(f"{'#' * level} {section.heading_path[-1]}")
        parts.extend(span.text for span in section.spans if span.text)
    return "\n\n".join(parts).strip()


def _extract_all_pages(
    doc: pypdfium2.PdfDocument,
    toc_map: dict[int, list[tuple[int, str]]],
    settings: ExtractionSettings,
    runner: OcrPageRunner,
) -> tuple[tuple[DocumentSection, ...], int]:
    stack: list[tuple[int, str]] = []
    current_heading: tuple[str, ...] = ()
    grouped: list[tuple[tuple[str, ...], list[PageSpan]]] = []
    ocr_page_count = 0
    for idx in range(len(doc)):
        if idx in toc_map:
            current_heading = _advance_heading_stack(stack, toc_map[idx])
        page = doc[idx]
        try:
            page_text, used_ocr = _extract_page_text(page, settings.ocr_min_page_chars, runner)
        finally:
            page.close()
        if used_ocr:
            ocr_page_count += 1
        _append_page_to_sections(grouped, current_heading, idx + 1, page_text)
    sections = tuple(
        DocumentSection(heading_path=heading, spans=tuple(spans)) for heading, spans in grouped
    )
    return (sections, ocr_page_count)


def _pdf_error_result(
    rejection_code: VerdictCode, detail: str, page_count: int = 0
) -> PdfExtractResult:
    return PdfExtractResult(
        full_markdown="",
        sections=(),
        page_count=page_count,
        ocr_page_count=0,
        rejection_code=rejection_code,
        detail=detail,
    )


def extract_pdf(
    file_path: Path,
    models_dir: Path,
    settings: ExtractionSettings,
    language_hint: LanguageCode | None,
    *,
    hint_from_record: bool,
) -> PdfExtractResult:
    try:
        doc = pypdfium2.PdfDocument(str(file_path))
    except pypdfium2.PdfiumError as exc:
        return _pdf_error_result("REJECTED_CORRUPT_FILE", f"PDF parser failed: {exc}")
    try:
        page_count = len(doc)
        if page_count > settings.max_pages:
            return _pdf_error_result(
                "REJECTED_TOO_LARGE",
                f"PDF has {page_count} pages, exceeding limit {settings.max_pages}",
                page_count,
            )
        toc_map = _build_toc_map(doc)
        runner = OcrPageRunner(
            session=OcrSession(models_dir),
            default_script=settings.ocr_default_script,
            language_hint=language_hint,
            hint_from_record=hint_from_record,
        )
        sections, ocr_page_count = _extract_all_pages(doc, toc_map, settings, runner)
    except pypdfium2.PdfiumError as exc:
        return _pdf_error_result("REJECTED_CORRUPT_FILE", f"PDF parser failed: {exc}")
    finally:
        doc.close()
    return PdfExtractResult(
        full_markdown=_build_pdf_markdown(sections),
        sections=sections,
        page_count=page_count,
        ocr_page_count=ocr_page_count,
        missing_script=runner.missing_script,
    )
