from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, Field, SecretStr

from m02_runtime.contracts import (
    CanonicalSourceId,
    DepthProfileName,
    EphemeralContactEmail,
    ExecutionMode,
    LanguageCode,
    RunId,
    SourceKind,
)
from m14_knowledge_store.contracts import PackSourceOutcome, PackSummary, SourceSummary
from m14_knowledge_store.contracts import ReadingListView as PackReadingList

MODULE_ID: str = "M15"
PACK_EXISTS_MESSAGE: str = "This pack already exists. Use resume to continue it."
IMPORT_SUFFIXES: tuple[str, ...] = (".pdf", ".epub", ".md", ".txt")
DEFAULT_LANGS: tuple[LanguageCode, ...] = ("en", "pt", "es", "fr", "de", "nl")
type LlmPreset = Literal["ollama_local", "openai", "gemini", "openrouter", "custom"]
type PipelineStage = Literal[
    "plan", "harvest", "rank", "review", "download", "extract", "store", "finish"
]
type SourceOutcome = PackSourceOutcome
type BuildStatus = Literal[
    "completed", "paused_for_review", "partial_with_errors", "cancelled", "failed"
]
type _StorageCheck = Literal["python_runtime", "sqlite_fulltext", "sqlite_vector", "staging_empty"]
type _ServiceCheck = Literal["embedding_model", "ocr_models", "ai_service", "browser"]
type DoctorCheckName = _StorageCheck | _ServiceCheck
type PositiveCount = Annotated[int, Field(ge=1, strict=True)]
type TopicSimilarity = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False, strict=True)]


class BuildSettings(BaseModel, frozen=True, extra="forbid"):
    default_depth_profile: DepthProfileName = Field(default="standard", description="Depth")
    default_execution_mode: ExecutionMode = Field(default="full_auto", description="Mode")
    min_topic_similarity: TopicSimilarity = Field(default=0.30, description="Topic min")
    fallback_min_topic_similarity: TopicSimilarity = Field(default=0.50, description="Fallback")
    topic_check_skip_languages: tuple[LanguageCode, ...] = Field(("yo",), description="Skip")
    default_selected_languages: tuple[LanguageCode, ...] = Field(DEFAULT_LANGS, description="UI")


class BuildCommand(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["build"] = "build"
    prompt: str = Field(description="Natural-language research topic")
    depth_profile: DepthProfileName | None = Field(default=None, description="Depth Profile")
    execution_mode: ExecutionMode | None = Field(default=None, description="Execution mode")
    search_languages: tuple[LanguageCode, ...] | None = Field(default=None, description="Languages")
    demo: Literal["none", "standard", "handoff"] = Field(default="none", description="Demo kit")
    contact_email: EphemeralContactEmail = Field(default=None, description="Per-run email")


class ResumeCommand(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["resume"] = "resume"
    topic_slug: str = Field(description="Pack to continue")
    execution_mode: ExecutionMode | None = Field(default=None, description="None reuses pack's")
    contact_email: EphemeralContactEmail = Field(default=None, description="Per-run email")


class ConfirmPlanCommand(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["confirm_plan"] = "confirm_plan"
    topic_slug: str = Field(description="Pack whose plan waits for review")
    excluded_numbers: tuple[PositiveCount, ...] = Field(default=(), description="Unticked items")


class QueryCommand(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["query"] = "query"
    topic_slug: str = Field(description="Pack to search")
    query_text: str = Field(description="Words to search for")
    top_k: PositiveCount | None = Field(default=None, description="Number of results wanted")


class InspectCommand(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["inspect"] = "inspect"
    topic_slug: str = Field(description="Pack to describe")


class GetReadingListCommand(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["reading_list"] = "reading_list"
    topic_slug: str = Field(description="Pack whose canonical works to list")


class ImportLocalSourceCommand(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["import_local_source"] = "import_local_source"
    topic_slug: str = Field(description="Pack that receives the file")
    file_path: Path = Field(description="Local .pdf, .epub, .md or .txt file, left untouched")
    canonical_id: CanonicalSourceId | None = Field(default=None, min_length=1, description="Work")
    title: str | None = Field(default=None, description="None keeps the listed title")
    authors: tuple[str, ...] = Field(default=(), description="Empty keeps the listed authors")
    isbn: str | None = Field(default=None, description="ISBN-10 or ISBN-13")
    doi: str | None = Field(default=None, description="DOI, with or without its resolver address")
    source_kind: SourceKind | None = Field(default=None, description="None keeps the listed kind")


class ListPacksCommand(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["list_packs"] = "list_packs"


class DoctorCommand(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["doctor"] = "doctor"
    provision: bool = Field(default=False, description="Download missing models first")


class BuildDefaultsCommand(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["build_defaults"] = "build_defaults"


class ConfigureLlmCommand(BaseModel, frozen=True, extra="forbid"):
    kind: Literal["configure_llm"] = "configure_llm"
    preset: LlmPreset = Field(description="AI service preset")
    base_url: str | None = Field(default=None, description="Base URL for the custom preset")
    model: str | None = Field(default=None, description="Model name entered by the operator")
    api_key: SecretStr | None = Field(default=None, description="API key, stored as a secret")


type _ActionCmd = BuildCommand | ResumeCommand | ConfirmPlanCommand | ImportLocalSourceCommand
type _PackCmd = QueryCommand | InspectCommand | ListPacksCommand | GetReadingListCommand
type _SysCmd = DoctorCommand | BuildDefaultsCommand | ConfigureLlmCommand
type PipelineCommand = Annotated[_ActionCmd | _PackCmd | _SysCmd, Field(discriminator="kind")]


class OperatorNotice(BaseModel, frozen=True, extra="forbid"):
    handoff_id: str = Field(description="Identifier the operator answers to")
    title: str = Field(description="Title of the source that needs the operator")
    page_url: str = Field(description="Page the operator should open")
    instruction: str = Field(description="What the operator should do")
    timeout_seconds: PositiveCount = Field(description="Seconds before the request times out")


class OperatorDecision(BaseModel, frozen=True, extra="forbid"):
    action: Literal["done", "skip", "timed_out"] = Field(description="Operator answer")


class OperatorPrompt(Protocol):
    def ask(self, notice: OperatorNotice) -> OperatorDecision: ...


class ReviewItem(BaseModel, frozen=True, extra="forbid"):
    number: int
    title: str
    role: Literal["primary", "reserve"]
    included: bool
    semantic_score: float


class ReviewPlanView(BaseModel, frozen=True, extra="forbid"):
    topic_slug: str
    items: tuple[ReviewItem, ...]


class PackSummaryView(PackSummary, frozen=True, extra="forbid"): ...


class SourceView(SourceSummary, frozen=True, extra="forbid"): ...


class ProviderDiagnostic(BaseModel, frozen=True, extra="forbid"):
    provider_name: str = Field(description="Harvest provider name")
    status: str = Field(description="Provider harvest outcome status")
    candidate_count: int = Field(ge=0, strict=True, description="Candidates returned")
    message: str | None = Field(default=None, description="Optional diagnostic detail")


class BuildSummary(BaseModel, frozen=True, extra="forbid"):
    run_id: RunId
    job_id: str | None
    topic_slug: str
    status: BuildStatus
    knowledge_pack_relpath: str
    sources_planned: int
    sources_committed: int
    sources_rejected: int
    sources_skipped_unavailable: int
    sources_deferred_human: int
    sources_failed: int
    sources_skipped_already_committed: int
    failure_message: str | None = None
    runtime_log_relpath: str
    ranking_mode: str | None = None
    provider_diagnostics: tuple[ProviderDiagnostic, ...] = ()


class QueryHit(BaseModel, frozen=True, extra="forbid"):
    number: int
    title: str
    heading_path: tuple[str, ...]
    page_start: int | None
    score: float
    snippet: str


class QueryResult(BaseModel, frozen=True, extra="forbid"):
    topic_slug: str
    retrieval_mode: Literal["hybrid", "keyword_only"]
    hits: tuple[QueryHit, ...]


class InspectResult(BaseModel, frozen=True, extra="forbid"):
    summary: PackSummaryView
    sources: tuple[SourceView, ...]


class ReadingListView(PackReadingList, InspectResult, frozen=True, extra="forbid"): ...


class ListPacksResult(BaseModel, frozen=True, extra="forbid"):
    packs: tuple[PackSummaryView, ...]


class DoctorCheck(BaseModel, frozen=True, extra="forbid"):
    name: DoctorCheckName
    ok: bool
    detail: str


class DoctorReport(BaseModel, frozen=True, extra="forbid"):
    checks: tuple[DoctorCheck, ...]


class SetupResult(BaseModel, frozen=True, extra="forbid"):
    saved: bool
    ai_service_reachable: bool


class BuildDefaults(BaseModel, frozen=True, extra="forbid"):
    search_languages: tuple[LanguageCode, ...]
    default_selected_languages: tuple[LanguageCode, ...] = ()
    depth_profile: DepthProfileName
    execution_mode: ExecutionMode


type PackResult = QueryResult | InspectResult | ListPacksResult | DoctorReport
type PipelineResult = BuildSummary | PackResult | SetupResult | BuildDefaults


class EventEnvelope(BaseModel, frozen=True, extra="forbid"):
    run_id: RunId = Field(description="Run that emitted the event")
    job_id: str | None = Field(description="Job inside the run, when there is one")
    staging_files_active: int = Field(ge=0, strict=True, description="Raw files on disk")


class StageChanged(EventEnvelope, frozen=True, extra="forbid"):
    kind: Literal["stage_changed"] = "stage_changed"
    stage: PipelineStage


class SourceStarted(EventEnvelope, frozen=True, extra="forbid"):
    kind: Literal["source_started"] = "source_started"
    number: int
    total: int
    title: str


class SourceFinished(EventEnvelope, frozen=True, extra="forbid"):
    kind: Literal["source_finished"] = "source_finished"
    number: int
    title: str
    outcome: SourceOutcome
    reason_code: str | None = None


class ReviewReady(EventEnvelope, frozen=True, extra="forbid"):
    kind: Literal["review_ready"] = "review_ready"
    plan: ReviewPlanView


class HandoffRequested(EventEnvelope, frozen=True, extra="forbid"):
    kind: Literal["handoff_requested"] = "handoff_requested"
    notice: OperatorNotice


class HandoffDeferred(EventEnvelope, frozen=True, extra="forbid"):
    kind: Literal["handoff_deferred"] = "handoff_deferred"
    title: str


class WarningRaised(EventEnvelope, frozen=True, extra="forbid"):
    kind: Literal["warning_raised"] = "warning_raised"
    message: str


class RunFinished(EventEnvelope, frozen=True, extra="forbid"):
    kind: Literal["run_finished"] = "run_finished"
    summary: BuildSummary


type _CoreEvent = StageChanged | SourceStarted | SourceFinished | ReviewReady
type _FlowEvent = HandoffRequested | HandoffDeferred | WarningRaised | RunFinished
type PipelineEvent = Annotated[_CoreEvent | _FlowEvent, Field(discriminator="kind")]
type EventSink = Callable[[PipelineEvent], None]


class PackNotFoundError(Exception):
    def __init__(self, topic_slug: str) -> None:
        super().__init__(f"No knowledge pack named {topic_slug!r}")
        self.topic_slug = topic_slug
