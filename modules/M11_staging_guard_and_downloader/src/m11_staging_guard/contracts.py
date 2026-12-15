import builtins
from collections.abc import Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Literal, Protocol, Self, override

from pydantic import BaseModel, Field, SecretStr, field_validator

from m02_runtime.contracts import CanonicalSourceId, SourceKind

__all__ = (
    "MODULE_ID",
    "AcquisitionChannel",
    "AcquisitionTarget",
    "BuildFolderBusy",
    "DestinationPolicy",
    "DownloadLimits",
    "ExtendedAccessPort",
    "ExtendedFetchResult",
    "ExtendedFetchStatus",
    "NoExtendedAccess",
    "SessionCookie",
    "StagedArtifact",
    "StagingDeleteFailed",
    "StagingGuard",
    "StagingOutcome",
    "StagingSettings",
    "StagingStatus",
    "TargetLink",
    "TargetLinkChannel",
)

type TargetLinkChannel = Literal["open_link", "open_access_locator"]
type AcquisitionChannel = Literal["open_link", "open_access_locator", "extended_access"]
type StagingStatus = Literal[
    "staged",
    "exceeded_byte_limit",
    "timed_out",
    "unavailable",
    "deferred_human",
    "failed",
]
type ExtendedFetchStatus = Literal[
    "resolved_url",
    "handoff_deferred",
    "unavailable",
    "skipped_unconfigured",
    "error",
]

MODULE_ID: str = "M11"
ALLOWED_EXTENDED_HEADERS: frozenset[str] = frozenset({"user-agent", "referer"})
MIN_PRINTABLE_ASCII: int = 32
MIN_PORT: int = 1
MAX_PORT: int = 65535


def _has_control_chars(text: str) -> bool:
    return any(ord(char) < MIN_PRINTABLE_ASCII for char in text)


class StagingContractError(ValueError):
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
    def invalid_port(cls, port: object) -> Self:
        return cls(f"loopback port must be an integer between 1 and 65535, got {port!r}")

    @classmethod
    def disallowed_header(cls, name: str) -> Self:
        return cls(f"request_headers allows only User-Agent and Referer, got {name!r}")


def _reject_bool_numeric(value: object) -> object:
    if isinstance(value, bool):
        raise StagingContractError.boolean_not_allowed()
    return value


class StagingSettings(BaseModel, frozen=True, extra="forbid"):
    max_bytes: int = Field(
        default=1073741824,
        ge=1,
        description="Maximum raw download size in bytes before stopping the transfer",
    )
    timeout_seconds: float = Field(
        default=1800.0,
        gt=0.0,
        allow_inf_nan=False,
        description="Maximum seconds allowed for downloading a single candidate link",
    )
    max_attempts: int = Field(
        default=3,
        ge=1,
        description="Maximum attempts for each download link including the first try",
    )
    delete_retry_seconds: float = Field(
        default=2.0,
        ge=0.0,
        allow_inf_nan=False,
        description="Seconds to retry deleting a staged file before halting the build",
    )

    @field_validator(
        "max_bytes",
        "timeout_seconds",
        "max_attempts",
        "delete_retry_seconds",
        mode="before",
    )
    @classmethod
    def _validate_numeric(cls, value: object) -> object:
        return _reject_bool_numeric(value)


class TargetLink(BaseModel, frozen=True, extra="forbid"):
    url: str = Field(min_length=1, description="HTTP or HTTPS download URL for the source")
    channel: TargetLinkChannel = Field(description="Open discovery channel that produced this URL")

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise StagingContractError.blank_value("url")
        if _has_control_chars(cleaned):
            raise StagingContractError.control_characters("url")
        return cleaned


class AcquisitionTarget(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId = Field(description="Canonical source identity to acquire")
    source_kind: SourceKind = Field(description="Domain kind of the source")
    title: str = Field(min_length=1, description="Human-readable source title")
    doi: str | None = Field(default=None, description="Optional normalized DOI")
    isbn: str | None = Field(default=None, description="Optional normalized ISBN-13")
    links: tuple[TargetLink, ...] = Field(
        default=(),
        description="Ordered open download links tried before consulting extended access",
    )
    allow_extended: bool = Field(default=True, description="Consult extended access on failure")


class DownloadLimits(BaseModel, frozen=True, extra="forbid"):
    max_bytes: int = Field(ge=1, description="Maximum raw download size in bytes")
    timeout_seconds: float = Field(
        gt=0.0,
        allow_inf_nan=False,
        description="Maximum seconds allowed for a download link",
    )
    max_attempts: int = Field(ge=1, description="Maximum attempts per link")

    @field_validator("max_bytes", "timeout_seconds", "max_attempts", mode="before")
    @classmethod
    def _validate_numeric(cls, value: object) -> object:
        return _reject_bool_numeric(value)


class DestinationPolicy(BaseModel, frozen=True, extra="forbid"):
    user_agent: str = Field(
        min_length=1,
        description="HTTP User-Agent header sent with every download request",
    )
    allowed_loopback_ports: tuple[int, ...] = Field(
        default=(),
        description="Loopback TCP ports explicitly permitted for self-tests or demo servers",
    )

    @field_validator("user_agent")
    @classmethod
    def _validate_user_agent(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise StagingContractError.blank_value("user_agent")
        if _has_control_chars(cleaned):
            raise StagingContractError.control_characters("user_agent")
        return cleaned

    @field_validator("allowed_loopback_ports", mode="before")
    @classmethod
    def _validate_ports(cls, value: object) -> object:
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            for item in value:
                if isinstance(item, bool) or not isinstance(item, int):
                    raise StagingContractError.invalid_port(item)
                if item < MIN_PORT or item > MAX_PORT:
                    raise StagingContractError.invalid_port(item)
        return value


class StagedArtifact(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId = Field(description="Canonical source identity of the file")
    acquisition_channel: AcquisitionChannel = Field(
        description="Channel through which the raw artifact was downloaded"
    )
    resolved_url: str = Field(min_length=1, description="Final URL after any allowed redirects")
    requested_url: str | None = Field(default=None, description="Original URL before redirects")
    path: Path = Field(description="Path to the leased raw file inside the staging directory")
    byte_size: int = Field(ge=0, description="Exact size in bytes of the staged raw file")
    sha256_hex: str = Field(
        min_length=64,
        max_length=64,
        description="Lowercase hexadecimal SHA-256 digest computed while streaming",
    )
    content_type_header: str | None = Field(
        default=None,
        description="HTTP Content-Type response header if supplied by the server",
    )
    attempts_used: int = Field(ge=1, description="Total download attempts made to stage this file")


class StagingOutcome(BaseModel, frozen=True, extra="forbid"):
    status: StagingStatus = Field(description="Final acquisition status for this source")
    artifact: StagedArtifact | None = Field(
        default=None,
        description="Leased raw artifact present only when status is staged",
    )
    failure_reason: str | None = Field(
        default=None,
        description="Human-readable explanation when the source could not be staged",
    )


class SessionCookie(BaseModel, frozen=True, extra="forbid"):
    name: str = Field(min_length=1, description="HTTP cookie name")
    value: SecretStr = Field(description="Secret HTTP cookie value, never logged")
    domain: str = Field(min_length=1, description="Cookie domain scope")
    path: str = Field(min_length=1, description="Cookie path scope")


class ExtendedFetchResult(BaseModel, frozen=True, extra="forbid"):
    status: ExtendedFetchStatus = Field(description="Outcome reported by the extended access port")
    resolved_url: str | None = Field(
        default=None,
        description="Download URL returned when status is resolved_url",
    )
    cookies: tuple[SessionCookie, ...] = Field(
        default=(),
        description="Domain-scoped session cookies transferred to the bounded downloader",
    )
    request_headers: tuple[tuple[str, str], ...] = Field(
        default=(),
        description="Optional User-Agent and Referer headers forwarded with the download",
    )
    detail: str = Field(description="Human-readable status detail without secrets")

    @field_validator("request_headers")
    @classmethod
    def _validate_request_headers(
        cls,
        headers: tuple[tuple[str, str], ...],
    ) -> tuple[tuple[str, str], ...]:
        for name, header_value in headers:
            if name.strip().lower() not in ALLOWED_EXTENDED_HEADERS:
                raise StagingContractError.disallowed_header(name)
            if _has_control_chars(name) or _has_control_chars(header_value):
                raise StagingContractError.control_characters("request_headers")
        return headers


class ExtendedAccessPort(Protocol):
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult: ...


class NoExtendedAccess(ExtendedAccessPort):
    @override
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        return ExtendedFetchResult(
            status="skipped_unconfigured",
            detail=f"Extended access is not configured for {target.canonical_id}",
        )


class StagingGuard(Protocol):
    def acquire(self, target: AcquisitionTarget) -> AbstractContextManager[StagingOutcome]: ...


class BuildFolderBusy(builtins.Exception):
    def __init__(self, message: str = "Another build is using this app folder") -> None:
        super().__init__(message)


class StagingDeleteFailed(builtins.Exception):
    def __init__(self, path: Path) -> None:
        self.path = path
        super().__init__(f"Cannot delete the raw file {path}; close any program using it")
