from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, SecretStr, field_validator

from m02_runtime.contracts import (
    CanonicalSourceId,
    DepthProfileName,
    EphemeralContactEmail,
    ExecutionMode,
    LanguageCode,
    SourceKind,
)
from m15_pipeline.contracts import IMPORT_SUFFIXES, LlmPreset

MODULE_ID: str = "M17"
AUTH_HEADER_NAME: str = "X-RAG-Forge-Token"
AUTH_QUERY_NAME: str = "token"
BUSY_MESSAGE: str = "A build is already running"
IMPORT_BUSY_MESSAGE: str = "A file import is already running"
ALLOWED_HOSTS: tuple[str, ...] = ("127.0.0.1", "localhost")
LOOPBACK_HOST: str = "127.0.0.1"

type JobStatus = Literal[
    "running", "paused_for_review", "awaiting_handoff", "completed", "cancelled", "failed"
]
type PositiveNumber = Annotated[int, Field(ge=1, strict=True)]


class WebUiSettings(BaseModel, frozen=True, extra="forbid"):
    port: int = Field(default=8765, ge=0, le=65535, description="First port to try")
    port_attempts: int = Field(default=10, ge=1, le=1000, description="Extra ports to try")
    auto_open_browser: bool = Field(default=True, description="Open the page after start")
    max_upload_bytes: int = Field(default=268435456, ge=1, description="Largest attached file")


class WebStartBuildPayload(BaseModel, frozen=True, extra="forbid"):
    prompt: str = Field(description="Natural-language research topic")
    depth_profile: DepthProfileName | None = Field(default=None, description="Depth Profile")
    execution_mode: ExecutionMode | None = Field(default=None, description="Execution mode")
    search_languages: tuple[LanguageCode, ...] | None = Field(
        default=None, description="Search Languages ticked in the form"
    )
    demo: Literal["none", "standard", "handoff"] = Field(default="none", description="Demo kit")
    contact_email: EphemeralContactEmail = Field(
        default=None, description="Per-run contact email, never saved"
    )

    @field_validator("prompt")
    @classmethod
    def _prompt_not_blank(cls, value: str) -> str:
        if not value.strip():
            message = "prompt must not be empty"
            raise ValueError(message)
        return value


class WebResumeBuildPayload(BaseModel, frozen=True, extra="forbid"):
    execution_mode: ExecutionMode | None = Field(default=None, description="None reuses the pack's")
    contact_email: EphemeralContactEmail = Field(
        default=None, description="Per-run contact email, never saved"
    )


class WebConfirmPlanPayload(BaseModel, frozen=True, extra="forbid"):
    excluded_numbers: tuple[PositiveNumber, ...] = Field(
        default=(), description="Plan numbers the operator unticked"
    )


class WebHandoffDecision(BaseModel, frozen=True, extra="forbid"):
    action: Literal["done", "skip"] = Field(description="Operator answer for the handoff")


class WebSetupPayload(BaseModel, frozen=True, extra="forbid"):
    preset: LlmPreset = Field(description="AI service preset")
    base_url: str | None = Field(default=None, description="Base URL for the custom preset")
    model: str | None = Field(default=None, description="Model name")
    api_key: SecretStr | None = Field(default=None, description="API key, never returned")


class WebSearchPayload(BaseModel, frozen=True, extra="forbid"):
    topic_slug: str = Field(description="Pack to search")
    query_text: str = Field(description="Words to search for")
    top_k: PositiveNumber | None = Field(default=None, description="Number of results wanted")


class WebImportDetails(BaseModel, frozen=True, extra="forbid"):
    filename: str = Field(min_length=1, max_length=255, description="Name of the chosen file")
    canonical_id: CanonicalSourceId | None = Field(
        default=None, min_length=1, description="Reading-list entry the file belongs to"
    )
    title: str | None = Field(default=None, description="Title, when the work is not listed yet")
    authors: tuple[str, ...] = Field(default=(), description="Authors of the work")
    isbn: str | None = Field(default=None, description="ISBN-10 or ISBN-13")
    doi: str | None = Field(default=None, description="DOI of the work")
    source_kind: SourceKind | None = Field(default=None, description="Kind of the work")


class WebBuildJobResponse(BaseModel, frozen=True, extra="forbid"):
    job_id: str = Field(description="Identifier of the build job")
    topic_slug: str = Field(description="Pack the job builds")
    events_url: str = Field(description="Server-sent events address for the job")
    status: JobStatus = Field(description="Where the job stands now")


class WebHandoffAck(BaseModel, frozen=True, extra="forbid"):
    handoff_id: str = Field(description="Handoff that received the answer")
    action: Literal["done", "skip"] = Field(description="Answer that was delivered")


class WebUiError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message

    @classmethod
    def busy(cls, message: str = BUSY_MESSAGE) -> Self:
        return cls(409, message)

    @classmethod
    def unsupported_file(cls) -> Self:
        return cls(415, f"Choose one of these file types: {', '.join(IMPORT_SUFFIXES)}")

    @classmethod
    def upload_too_large(cls, max_bytes: int) -> Self:
        return cls(413, f"The file is larger than {max_bytes} bytes")

    @classmethod
    def import_failed(cls, message: str) -> Self:
        return cls(422, message)

    @classmethod
    def upload_not_removed(cls, folder: str) -> Self:
        return cls(500, f"The file was imported, but its copy in {folder} could not be deleted")

    @classmethod
    def unknown_job(cls, job_id: str) -> Self:
        return cls(404, f"No build job named {job_id!r}")

    @classmethod
    def unknown_handoff(cls, handoff_id: str) -> Self:
        return cls(404, f"No handoff named {handoff_id!r} is waiting")

    @classmethod
    def not_paused(cls, job_id: str) -> Self:
        return cls(409, f"Build job {job_id!r} is not waiting for review")

    @classmethod
    def forbidden(cls) -> Self:
        return cls(403, "Request refused")
