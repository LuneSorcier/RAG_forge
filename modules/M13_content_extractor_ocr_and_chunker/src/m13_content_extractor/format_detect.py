import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from m13_content_extractor.contracts import DetectedFormat, VerdictCode
from m13_content_extractor.text_encoding import detect_text_encoding

PDF_MAGIC: bytes = b"%PDF-"
ZIP_MAGICS: tuple[bytes, ...] = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
PDF_TAIL_WINDOW: int = 1024
HEADER_READ_BYTES: int = 4096
SCAN_CHUNK_BYTES: int = 65536
SCAN_OVERLAP_BYTES: int = 16
PDF_STARTXREF: bytes = b"startxref"
PDF_EOF: bytes = b"%%EOF"
HTML_START_PATTERN: re.Pattern[bytes] = re.compile(
    rb"^(?:<!doctype\s+html|<html\b|<\?xml\b[^>]*>\s*<(?:!doctype\s+html|html\b)|<head\b|<body\b)",
    re.IGNORECASE,
)
HTML_CONTENT_TYPES: frozenset[str] = frozenset({"text/html", "application/xhtml+xml"})
PDF_CONTENT_TYPES: frozenset[str] = frozenset({"application/pdf", "application/x-pdf"})
EPUB_CONTENT_TYPES: frozenset[str] = frozenset({"application/epub+zip"})
HTML_SUFFIXES: frozenset[str] = frozenset({".html", ".htm", ".xhtml"})
MARKDOWN_SUFFIXES: frozenset[str] = frozenset({".md", ".markdown"})
PDF_URL_PATH_MARKERS: tuple[str, ...] = ("/pdf/", "/content/pdf/")


@dataclass(frozen=True)
class FormatProbe:
    detected_format: DetectedFormat
    rejection_code: VerdictCode | None = None
    detail: str | None = None
    detected_encoding: str | None = None


def _normalized_content_type(declared_content_type: str | None) -> str:
    if declared_content_type is None:
        return ""
    return declared_content_type.split(";", maxsplit=1)[0].strip().lower()


def _requested_url_targets_pdf(requested_url: str | None) -> bool:
    if not requested_url:
        return False
    try:
        path = urlsplit(requested_url.strip()).path.lower()
    except ValueError:
        return False
    return path.endswith(".pdf") or any(marker in path for marker in PDF_URL_PATH_MARKERS)


def is_declared_or_named_pdf_or_epub(
    file_path: Path,
    declared_content_type: str | None,
    requested_url: str | None = None,
) -> Literal["pdf", "epub"] | None:
    suffix = file_path.suffix.lower()
    ctype = _normalized_content_type(declared_content_type)
    if suffix == ".pdf" or ctype in PDF_CONTENT_TYPES or _requested_url_targets_pdf(requested_url):
        return "pdf"
    if suffix == ".epub" or ctype in EPUB_CONTENT_TYPES:
        return "epub"
    return None


def looks_like_html_bytes(raw_bytes: bytes) -> bool:
    trimmed = raw_bytes.lstrip(b"\xef\xbb\xbf \t\r\n")
    return HTML_START_PATTERN.match(trimmed) is not None


def _file_contains_token(file_path: Path, token: bytes) -> bool:
    overlap = b""
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(SCAN_CHUNK_BYTES)
            if not chunk:
                return False
            window = overlap + chunk
            if token in window:
                return True
            overlap = window[-SCAN_OVERLAP_BYTES:]


def _check_pdf_trailer_file(file_path: Path) -> FormatProbe:
    size = file_path.stat().st_size
    with file_path.open("rb") as handle:
        if size > PDF_TAIL_WINDOW:
            handle.seek(size - PDF_TAIL_WINDOW)
        tail = handle.read(PDF_TAIL_WINDOW)
    if PDF_EOF not in tail or not _file_contains_token(file_path, PDF_STARTXREF):
        return FormatProbe(
            detected_format="pdf",
            rejection_code="REJECTED_CORRUPT_FILE",
            detail="PDF is missing startxref or %%EOF trailer",
        )
    return FormatProbe(detected_format="pdf")


def _detect_text_or_html(
    raw_bytes: bytes,
    file_path: Path,
    declared_content_type: str | None,
    language_hint: str | None = None,
) -> FormatProbe:
    ctype = _normalized_content_type(declared_content_type)
    is_html = looks_like_html_bytes(raw_bytes) or ctype in HTML_CONTENT_TYPES
    encoding = detect_text_encoding(
        raw_bytes, declared_content_type, language_hint, is_html=is_html
    )
    if encoding is None:
        return FormatProbe(
            detected_format="unknown",
            rejection_code="REJECTED_CORRUPT_FILE",
            detail="File is not a recognized binary format or valid text encoding",
        )
    suffix = file_path.suffix.lower()
    if is_html or suffix in HTML_SUFFIXES:
        return FormatProbe(detected_format="html", detected_encoding=encoding)
    if suffix in MARKDOWN_SUFFIXES or ctype == "text/markdown":
        return FormatProbe(detected_format="markdown", detected_encoding=encoding)
    return FormatProbe(detected_format="text", detected_encoding=encoding)


def _detect_binary_or_text(
    header: bytes,
    file_path: Path,
    declared_content_type: str | None,
    declared_bin: Literal["pdf", "epub"] | None,
    language_hint: str | None = None,
) -> FormatProbe:
    if header.startswith(PDF_MAGIC):
        return _check_pdf_trailer_file(file_path)
    if header.startswith(ZIP_MAGICS):
        return FormatProbe(detected_format="epub")
    if declared_bin is not None:
        return FormatProbe(
            detected_format="unknown",
            rejection_code="REJECTED_CORRUPT_FILE",
            detail=f"File does not have valid {declared_bin.upper()} signature",
        )
    return _detect_text_or_html(
        file_path.read_bytes(), file_path, declared_content_type, language_hint
    )


def detect_format_and_precheck(
    file_path: Path,
    declared_content_type: str | None,
    requested_url: str | None = None,
    language_hint: str | None = None,
) -> FormatProbe:
    with file_path.open("rb") as handle:
        header = handle.read(HEADER_READ_BYTES)
    declared_bin = is_declared_or_named_pdf_or_epub(file_path, declared_content_type, requested_url)
    if declared_bin is not None and looks_like_html_bytes(header):
        return FormatProbe(
            detected_format="html",
            rejection_code="REJECTED_HTML_ERROR_PAGE",
            detail=f"HTML error page returned instead of {declared_bin.upper()}",
        )
    return _detect_binary_or_text(
        header, file_path, declared_content_type, declared_bin, language_hint
    )
