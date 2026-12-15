from collections.abc import Callable
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, Field, field_validator, model_validator

from m02_runtime.contracts import CanonicalSourceId, LanguageCode, ScriptName, SourceKind

__all__ = (
    "DEFAULT_CHUNK_OVERLAP_TOKENS",
    "DEFAULT_MAX_CHUNK_TOKENS",
    "DEFAULT_MAX_LINKED_DOCUMENTS",
    "DEFAULT_MAX_PAGES",
    "DEFAULT_MAX_UNPACKED_BYTES",
    "DEFAULT_MIN_CHARS_PER_PAGE",
    "DEFAULT_OCR_MIN_PAGE_CHARS",
    "DEFAULT_TIMEOUT_SECONDS",
    "MODULE_ID",
    "DetectedFormat",
    "ExtractedChunk",
    "ExtractionOutcome",
    "ExtractionRequest",
    "ExtractionSettings",
    "IntegrityVerdict",
    "OcrModelReport",
    "OcrRuntimeStatus",
    "TokenCounter",
    "VerdictCode",
)

type VerdictCode = Literal[
    "VALID_EMBEDDED_TEXT",
    "VALID_OCR_TEXT",
    "REJECTED_CORRUPT_FILE",
    "REJECTED_HTML_ERROR_PAGE",
    "REJECTED_EMPTY_OR_STUB",
    "REJECTED_TOO_LARGE",
    "REJECTED_EXTRACTION_TIMEOUT",
]
type DetectedFormat = Literal["pdf", "epub", "html", "markdown", "text", "unknown"]
type TokenCounter = Callable[[str], int]

MODULE_ID: str = "M13"
DEFAULT_TIMEOUT_SECONDS: float = 900.0
DEFAULT_MIN_CHARS_PER_PAGE: int = 200
DEFAULT_OCR_MIN_PAGE_CHARS: int = 20
DEFAULT_MAX_PAGES: int = 2000
DEFAULT_MAX_UNPACKED_BYTES: int = 209715200
DEFAULT_MAX_CHUNK_TOKENS: int = 480
DEFAULT_CHUNK_OVERLAP_TOKENS: int = 60
DEFAULT_MAX_LINKED_DOCUMENTS: int = 20
MIN_PRINTABLE_ASCII: int = 32


class ExtractionContractError(ValueError):
    @classmethod
    def boolean_not_allowed(cls) -> Self:
        return cls("numeric value must not be a boolean")

    @classmethod
    def blank_value(cls, field_name: str) -> Self:
        return cls(f"{field_name} must not be blank")

    @classmethod
    def control_characters(cls, field_name: str) -> Self:
        return cls(f"{field_name} must not contain control characters")

    @classmethod
    def overlap_not_smaller(cls, overlap: int, max_tokens: int) -> Self:
        return cls(f"chunk_overlap_tokens ({overlap}) must be < max_chunk_tokens ({max_tokens})")


def _reject_bool_numeric(value: object) -> object:
    if isinstance(value, bool):
        raise ExtractionContractError.boolean_not_allowed()
    return value


class ExtractionSettings(BaseModel, frozen=True, extra="forbid"):
    timeout_seconds: float = Field(
        default=DEFAULT_TIMEOUT_SECONDS,
        gt=0.0,
        allow_inf_nan=False,
        description="Maximum seconds allowed for child-process extraction of one file",
    )
    min_chars_per_page: int = Field(
        default=DEFAULT_MIN_CHARS_PER_PAGE,
        ge=0,
        description="Minimum average extracted characters per page before rejecting as empty",
    )
    ocr_min_page_chars: int = Field(
        default=DEFAULT_OCR_MIN_PAGE_CHARS,
        ge=0,
        description="Minimum embedded characters on a PDF page before running OCR",
    )
    max_pages: int = Field(
        default=DEFAULT_MAX_PAGES,
        ge=1,
        description="Maximum page count allowed for PDF documents",
    )
    max_unpacked_bytes: int = Field(
        default=DEFAULT_MAX_UNPACKED_BYTES,
        ge=1,
        description="Maximum total uncompressed size in bytes allowed for EPUB archives",
    )
    max_chunk_tokens: int = Field(
        default=DEFAULT_MAX_CHUNK_TOKENS,
        ge=1,
        description="Maximum token count allowed per extracted chunk",
    )
    chunk_overlap_tokens: int = Field(
        default=DEFAULT_CHUNK_OVERLAP_TOKENS,
        ge=0,
        description="Target token overlap between consecutive chunks inside the same section",
    )
    ocr_default_script: ScriptName = Field(
        default="latin",
        description="Fallback writing system used for OCR when no reliable language hint exists",
    )
    max_linked_documents: int = Field(
        default=DEFAULT_MAX_LINKED_DOCUMENTS,
        ge=0,
        description="Maximum document links (.pdf, .epub, .txt) collected from a web page",
    )

    @field_validator(
        "timeout_seconds",
        "min_chars_per_page",
        "ocr_min_page_chars",
        "max_pages",
        "max_unpacked_bytes",
        "max_chunk_tokens",
        "chunk_overlap_tokens",
        "max_linked_documents",
        mode="before",
    )
    @classmethod
    def _validate_numeric(cls, value: object) -> object:
        return _reject_bool_numeric(value)

    @model_validator(mode="after")
    def _validate_overlap(self) -> Self:
        if self.chunk_overlap_tokens >= self.max_chunk_tokens:
            raise ExtractionContractError.overlap_not_smaller(
                self.chunk_overlap_tokens,
                self.max_chunk_tokens,
            )
        return self


class ExtractionRequest(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId = Field(description="Canonical source identity being extracted")
    file_path: Path = Field(description="Path to the staged raw file to inspect and extract")
    declared_content_type: str | None = Field(
        default=None,
        description="Optional HTTP Content-Type header from download",
    )
    source_title: str = Field(min_length=1, description="Human-readable title of the source")
    source_kind: SourceKind = Field(description="Domain kind of the source")
    source_url: str | None = Field(
        default=None,
        description="Optional resolved URL used to absolutize linked document URLs on web pages",
    )
    requested_url: str | None = Field(
        default=None,
        description="Optional initial URL requested before any download redirects",
    )
    language_hint: LanguageCode | None = Field(
        default=None,
        description="Optional ISO 639-1 language hint for OCR model selection",
    )
    hint_from_record: bool = Field(
        default=False,
        description="True when language_hint came from provider metadata rather than query",
    )

    @field_validator("source_title")
    @classmethod
    def _validate_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ExtractionContractError.blank_value("source_title")
        if any(ord(char) < MIN_PRINTABLE_ASCII for char in cleaned):
            raise ExtractionContractError.control_characters("source_title")
        return cleaned


class OcrModelReport(BaseModel, frozen=True, extra="forbid"):
    installed: tuple[ScriptName, ...] = Field(
        description="Requested writing systems whose OCR models are present on disk"
    )
    not_installed: tuple[ScriptName, ...] = Field(
        description="Requested writing systems with available models not yet downloaded"
    )
    unavailable: tuple[ScriptName, ...] = Field(
        description="Requested writing systems for which no OCR recognition model exists"
    )


class OcrRuntimeStatus(BaseModel, frozen=True, extra="forbid"):
    ok: bool = Field(description="True when RapidOCR and ONNX Runtime load cleanly")
    detail: str | None = Field(
        default=None,
        description="Actionable diagnostic message when OCR runtime dependencies are missing",
    )


class IntegrityVerdict(BaseModel, frozen=True, extra="forbid"):
    passed: bool = Field(description="True only for VALID_EMBEDDED_TEXT and VALID_OCR_TEXT")
    verdict_code: VerdictCode = Field(description="Deterministic integrity verdict code")
    detected_format: DetectedFormat = Field(description="Detected file format")
    page_count: int = Field(ge=0, description="Page count (or virtual 3000-char pages)")
    ocr_page_count: int = Field(ge=0, description="Number of pages processed with OCR")
    extracted_char_count: int = Field(ge=0, description="Total extracted characters")
    detail: str | None = Field(
        default=None,
        description="Optional human-readable explanation for rejection or OCR status",
    )


class ExtractedChunk(BaseModel, frozen=True, extra="forbid"):
    chunk_id: str = Field(min_length=1, description="Deterministic unique chunk identifier")
    canonical_id: CanonicalSourceId = Field(description="Canonical source identity")
    chunk_index: int = Field(ge=0, description="Zero-based chunk index within the source")
    heading_path: tuple[str, ...] = Field(description="Active heading hierarchy for this chunk")
    page_start: int | None = Field(
        default=None,
        ge=1,
        description="First 1-based page number covered by this chunk, or None if unpaginated",
    )
    page_end: int | None = Field(
        default=None,
        ge=1,
        description="Last 1-based page number covered by this chunk, or None if unpaginated",
    )
    token_count: int = Field(ge=1, description="Token count measured by the injected counter")
    markdown_text: str = Field(min_length=1, description="Extracted Markdown text of this chunk")


class ExtractionOutcome(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId = Field(description="Canonical source identity")
    verdict: IntegrityVerdict = Field(description="Deterministic integrity verdict")
    full_markdown: str | None = Field(
        default=None,
        description="Full extracted Markdown when verdict.passed is True",
    )
    chunks: tuple[ExtractedChunk, ...] = Field(
        default=(),
        description="Heading-aware chunks when verdict.passed is True",
    )
    linked_documents: tuple[str, ...] = Field(
        default=(),
        description="Unique document links (.pdf, .epub, .txt) found on HTML pages",
    )
