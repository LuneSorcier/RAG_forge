import builtins
from typing import Annotated, Literal, Protocol, Self

from pydantic import BaseModel, Field, model_validator

from m02_runtime.contracts import CanonicalSourceId, ExecutionMode, LanguageCode, SourceKind

__all__ = (
    "MODULE_ID",
    "PACK_FORMAT_VERSION",
    "VECTOR_UNAVAILABLE_MESSAGE",
    "AcquisitionChannel",
    "ChunkInput",
    "ChunkLedgerRow",
    "CommitReceipt",
    "HybridQueryRequest",
    "HybridQueryResponse",
    "HybridSearchHit",
    "OutcomeSummary",
    "PackDeleteRefused",
    "PackOpenRequest",
    "PackReader",
    "PackSourceOutcome",
    "PackStoreUnavailable",
    "PackSummary",
    "PackWriter",
    "ProvenanceCounts",
    "ProvenanceManifest",
    "ProvenanceSourceEntry",
    "ReadingListEntry",
    "ReadingListStatus",
    "ReadingListView",
    "RetrievalSettings",
    "SourceCommitRecord",
    "SourceOutcomeRecord",
    "SourceSummary",
    "SqliteCapabilities",
)

MODULE_ID: str = "M14"
PACK_FORMAT_VERSION: Literal["1"] = "1"
PAGE_ORDER_MESSAGE: str = "page_end must not be before page_start"
VECTOR_UNAVAILABLE_MESSAGE: str = "vector search is not available on this computer"

type AcquisitionChannel = Literal[
    "open_link", "open_access_locator", "extended_access", "local_import"
]
type FailedOutcome = Literal["rejected", "skipped_unavailable", "deferred_human", "failed"]
type PackSourceOutcome = Literal["committed"] | FailedOutcome
type ReadingListStatus = Literal["full_text_indexed", "cataloged_full_text_needed"]
type LookupLink = Annotated[str, Field(pattern=r"^https?://[^\s<>\"]+$")]


class RetrievalSettings(BaseModel, frozen=True, extra="forbid"):
    candidates_per_arm: int = Field(default=50, ge=1, strict=True, description="Hits per arm")
    rrf_k: int = Field(default=60, ge=1, strict=True, description="Reciprocal Rank Fusion k")
    default_top_k: int = Field(default=8, ge=1, strict=True, description="Hits when unset")
    max_top_k: int = Field(default=50, ge=1, strict=True, description="Largest allowed top_k")


class PackOpenRequest(BaseModel, frozen=True, extra="forbid"):
    topic_slug: str = Field(pattern=r"^[a-z0-9-]{1,80}$", description="Pack folder name")
    canonical_title: str = Field(min_length=1, description="Human title of the topic")
    brief_hash: str = Field(description="Hash of the research brief the pack answers")
    execution_mode: ExecutionMode = Field(default="full_auto", description="Build mode")


class ChunkInput(BaseModel, frozen=True, extra="forbid"):
    chunk_index: int = Field(ge=0, description="Position of the piece inside its source")
    heading_path: tuple[str, ...] = Field(description="Headings above the piece")
    page_start: int | None = Field(ge=1, description="First page of the piece, when known")
    page_end: int | None = Field(ge=1, description="Last page of the piece, when known")
    text: str = Field(min_length=1, description="Text of the piece")

    @model_validator(mode="after")
    def _pages_in_order(self) -> Self:
        start, end = self.page_start, self.page_end
        if start is not None and end is not None and end < start:
            raise ValueError(PAGE_ORDER_MESSAGE)
        return self


class SourceCommitRecord(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId
    title: str
    authors: tuple[str, ...]
    publication_year: int | None
    doi: str | None
    isbn: str | None
    arxiv_id: str | None
    license_label: str | None
    source_kind: SourceKind
    acquisition_channel: AcquisitionChannel
    resolved_url: str
    sha256_hex: str
    byte_size: int = Field(ge=0, description="Size of the downloaded file in bytes")
    verdict_code: Literal["VALID_EMBEDDED_TEXT", "VALID_OCR_TEXT"]
    language: LanguageCode | None
    linked_documents: tuple[str, ...]
    full_markdown: str
    chunks: tuple[ChunkInput, ...] = Field(min_length=1, description="Pieces to index")


class SourceOutcomeRecord(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId
    title: str
    authors: tuple[str, ...]
    source_kind: SourceKind
    outcome: FailedOutcome
    reason_code: str
    detail: str
    publication_year: int | None = None
    doi: str | None = None
    isbn: str | None = None
    arxiv_id: str | None = None
    license_label: str | None = None
    language: LanguageCode | None = None
    acquisition_channel: AcquisitionChannel | None = None
    resolved_url: str | None = None
    sha256_hex: str | None = None
    byte_size: int | None = Field(default=None, ge=0, description="File size in bytes")
    verdict_code: str | None = None


class HybridQueryRequest(BaseModel, frozen=True, extra="forbid"):
    query_text: str = Field(description="Words to search for")
    top_k: int | None = Field(default=None, ge=1, description="Hits wanted; None uses default")


class CommitReceipt(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId
    chunk_count: int
    corpus_file: str


class SqliteCapabilities(BaseModel, frozen=True, extra="forbid"):
    fts5_available: bool
    vec_available: bool
    detail: str | None = None


class PackSummary(BaseModel, frozen=True, extra="forbid"):
    topic_slug: str
    canonical_title: str
    source_count: int
    chunk_count: int
    embedding_model: str
    execution_mode: ExecutionMode
    sealed: bool


class SourceSummary(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId
    title: str
    outcome: PackSourceOutcome
    chunk_count: int


class OutcomeSummary(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId
    outcome: PackSourceOutcome


class ProvenanceCounts(BaseModel, frozen=True, extra="forbid"):
    committed: int
    rejected: int
    skipped_unavailable: int
    deferred_human: int
    failed: int


class ProvenanceSourceEntry(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId
    title: str
    authors: tuple[str, ...]
    publication_year: int | None
    doi: str | None
    isbn: str | None
    arxiv_id: str | None
    license_label: str | None
    source_kind: SourceKind
    language: LanguageCode | None
    outcome: PackSourceOutcome
    reason_code: str | None
    acquisition_channel: AcquisitionChannel | None
    resolved_url: str | None
    sha256_hex: str | None
    byte_size: int | None
    verdict_code: str | None
    chunk_count: int
    corpus_file: str | None
    recorded_utc: str


class ProvenanceManifest(BaseModel, frozen=True, extra="forbid"):
    pack_format_version: Literal["1"]
    topic_slug: str
    canonical_title: str
    brief_hash: str
    embedding_model: str
    embedding_dimensions: int
    created_utc: str
    sealed_utc: str | None
    counts: ProvenanceCounts
    sources: tuple[ProvenanceSourceEntry, ...]


class ReadingListEntry(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId
    title: str = Field(min_length=1, description="Title of the canonical work")
    authors: tuple[str, ...]
    publication_year: int | None
    source_kind: SourceKind
    isbn: str | None
    doi: str | None
    rationale: str = Field(description="Why the work matters for the topic")
    status: ReadingListStatus = Field(description="Whether the full text is in the pack")
    lookup_links: tuple[LookupLink, ...] = Field(description="Where to find the work")


class ReadingListView(BaseModel, frozen=True, extra="forbid"):
    topic_slug: str
    entries: tuple[ReadingListEntry, ...]


class ChunkLedgerRow(BaseModel, frozen=True, extra="forbid"):
    chunk_id: str
    canonical_id: CanonicalSourceId
    chunk_index: int
    heading_path: tuple[str, ...]
    page_start: int | None
    page_end: int | None
    token_count: int
    text: str


class HybridSearchHit(BaseModel, frozen=True, extra="forbid"):
    chunk_id: str
    canonical_id: CanonicalSourceId
    source_title: str
    heading_path: tuple[str, ...]
    page_start: int | None
    score: float
    keyword_rank: int | None
    semantic_rank: int | None
    snippet: str


class HybridQueryResponse(BaseModel, frozen=True, extra="forbid"):
    topic_slug: str
    embedding_model: str
    retrieval_mode: Literal["hybrid", "keyword_only"]
    hits: tuple[HybridSearchHit, ...]


class PackStoreUnavailable(builtins.Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class PackDeleteRefused(builtins.Exception):
    def __init__(self, topic_slug: str) -> None:
        super().__init__(f"only demo- packs can be deleted, not {topic_slug!r}")
        self.topic_slug = topic_slug


class PackWriter(Protocol):
    def committed_ids(self) -> frozenset[CanonicalSourceId]: ...

    def recorded_outcomes(self) -> tuple[OutcomeSummary, ...]: ...

    def commit_source(self, record: SourceCommitRecord) -> CommitReceipt: ...

    def record_outcome(self, record: SourceOutcomeRecord) -> None: ...

    def upsert_reading_list(self, entries: tuple[ReadingListEntry, ...]) -> None: ...

    def reading_list(self) -> tuple[ReadingListEntry, ...]: ...

    def save_plan_text(self, text: str) -> None: ...

    def load_plan_text(self) -> str | None: ...

    def seal(self) -> None: ...


class PackReader(Protocol):
    def search(self, request: HybridQueryRequest) -> HybridQueryResponse: ...

    def list_sources(self) -> tuple[SourceSummary, ...]: ...

    def get_source_markdown(self, canonical_id: CanonicalSourceId) -> str | None: ...

    def get_manifest(self) -> ProvenanceManifest: ...

    def reading_list(self) -> ReadingListView: ...

    def summary(self) -> PackSummary: ...
