import builtins
import re
from collections.abc import Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Literal, Protocol, Self, override

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator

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
    "LocalFileSpec",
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
    "staged", "exceeded_byte_limit", "timed_out", "unavailable", "deferred_human", "failed"
]
type ExtendedFetchStatus = Literal[
    "resolved_url", "local_file", "handoff_deferred", "unavailable", "skipped_unconfigured", "error"
]

MODULE_ID: str = "M11"
ALLOWED_EXTENDED_HEADERS: frozenset[str] = frozenset({"user-agent", "referer"})
MIN_PRINTABLE_ASCII: int = 32
MIN_PORT: int = 1
MAX_PORT: int = 65535
EXT_PATTERN: re.Pattern[str] = re.compile(r"^\.[a-z0-9]{1,16}$")
SHA256_PATTERN: re.Pattern[str] = re.compile(r"^[0-9a-f]{64}$")


def _has_control_chars(text: str) -> bool:
    return any(ord(char) < MIN_PRINTABLE_ASCII for char in text)


def _clean_text(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise StagingContractError.blank_value(field_name)
    if _has_control_chars(cleaned):
        raise StagingContractError.control_characters(field_name)
    return cleaned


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

    @classmethod
    def invalid_ext(cls, value: str) -> Self:
        return cls(f"ext must be a simple file extension, got {value!r}")

    @classmethod
    def invalid_sha256(cls) -> Self:
        return cls("sha256 must be 64 hexadecimal characters")

    @classmethod
    def local_file_mismatch(cls, *, expected_present: bool) -> Self:
        if expected_present:
            return cls("local_file is required when status is local_file")
        return cls("local_file is allowed only when status is local_file")


def _reject_bool_numeric(value: object) -> object:
    if isinstance(value, bool):
        raise StagingContractError.boolean_not_allowed()
    return value


class StagingSettings(BaseModel, frozen=True, extra="forbid"):
    max_bytes: int = Field(default=1073741824, ge=1, description="Max raw download bytes")
    timeout_seconds: float = Field(default=1800.0, gt=0.0, allow_inf_nan=False)
    max_attempts: int = Field(default=3, ge=1, description="Max download attempts per link")
    delete_retry_seconds: float = Field(default=2.0, ge=0.0, allow_inf_nan=False)
    wayback_rescue_enabled: bool = Field(default=False, description="Try Wayback on 404/410/DNS")

    @field_validator(
        "max_bytes", "timeout_seconds", "max_attempts", "delete_retry_seconds", mode="before"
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
        return _clean_text(value, "url")


class AcquisitionTarget(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId = Field(description="Canonical source identity to acquire")
    source_kind: SourceKind = Field(description="Domain kind of the source")
    title: str = Field(min_length=1, description="Human-readable source title")
    authors: tuple[str, ...] = Field(default=(), description="Optional ordered source authors")
    publication_year: int | None = Field(default=None, strict=True, description="Publication year")
    doi: str | None = Field(default=None, description="Optional normalized DOI")
    isbn: str | None = Field(default=None, description="Optional normalized ISBN-13")
    links: tuple[TargetLink, ...] = Field(default=(), description="Ordered open download links")
    allow_extended: bool = Field(default=True, description="Consult extended access on failure")


class DownloadLimits(BaseModel, frozen=True, extra="forbid"):
    max_bytes: int = Field(ge=1, description="Maximum raw download size in bytes")
    timeout_seconds: float = Field(gt=0.0, allow_inf_nan=False, description="Max seconds per link")
    max_attempts: int = Field(ge=1, description="Maximum attempts per link")

    @field_validator("max_bytes", "timeout_seconds", "max_attempts", mode="before")
    @classmethod
    def _validate_numeric(cls, value: object) -> object:
        return _reject_bool_numeric(value)


class DestinationPolicy(BaseModel, frozen=True, extra="forbid"):
    user_agent: str = Field(min_length=1, description="HTTP User-Agent header for downloads")
    allowed_loopback_ports: tuple[int, ...] = Field(default=(), description="Loopback ports")

    @field_validator("user_agent")
    @classmethod
    def _validate_user_agent(cls, value: str) -> str:
        return _clean_text(value, "user_agent")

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
    acquisition_channel: AcquisitionChannel = Field(description="Channel that acquired the file")
    resolved_url: str = Field(min_length=1, description="Final URL or URI of the staged artifact")
    requested_url: str | None = Field(default=None, description="Original URL before redirects")
    path: Path = Field(description="Path to the leased raw file inside the staging directory")
    byte_size: int = Field(ge=0, description="Exact size in bytes of the staged raw file")
    sha256_hex: str = Field(min_length=64, max_length=64, description="Lowercase hex SHA-256")
    content_type_header: str | None = Field(default=None, description="Optional HTTP Content-Type")
    attempts_used: int = Field(ge=1, description="Total attempts made to stage this file")


class StagingOutcome(BaseModel, frozen=True, extra="forbid"):
    status: StagingStatus = Field(description="Final acquisition status for this source")
    artifact: StagedArtifact | None = Field(default=None, description="Artifact when staged")
    failure_reason: str | None = Field(default=None, description="Reason when not staged")


class SessionCookie(BaseModel, frozen=True, extra="forbid"):
    name: str = Field(min_length=1, description="HTTP cookie name")
    value: SecretStr = Field(description="Secret HTTP cookie value, never logged")
    domain: str = Field(min_length=1, description="Cookie domain scope")
    path: str = Field(min_length=1, description="Cookie path scope")


class LocalFileSpec(BaseModel, frozen=True, extra="forbid"):
    path: Path = Field(description="Path to an adapter-supplied local file")
    ext: str = Field(min_length=1, description="File extension such as .pdf or .epub")
    size_bytes: int = Field(strict=True, ge=1, description="Expected file size in bytes")
    sha256: str = Field(min_length=64, max_length=64, description="Expected 64-char hex SHA-256")
    source_uri: str = Field(min_length=1, description="Logical source URI without secrets")

    @field_validator("path")
    @classmethod
    def _validate_path(cls, value: Path) -> Path:
        if _has_control_chars(str(value)):
            raise StagingContractError.control_characters("path")
        return value

    @field_validator("ext")
    @classmethod
    def _validate_ext(cls, value: str) -> str:
        cleaned = _clean_text(value, "ext").lower()
        normalized = cleaned if cleaned.startswith(".") else f".{cleaned}"
        if EXT_PATTERN.fullmatch(normalized) is None:
            raise StagingContractError.invalid_ext(value)
        return normalized

    @field_validator("sha256")
    @classmethod
    def _validate_sha256(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if SHA256_PATTERN.fullmatch(cleaned) is None:
            raise StagingContractError.invalid_sha256()
        return cleaned

    @field_validator("source_uri")
    @classmethod
    def _validate_source_uri(cls, value: str) -> str:
        return _clean_text(value, "source_uri")


class ExtendedFetchResult(BaseModel, frozen=True, extra="forbid"):
    status: ExtendedFetchStatus = Field(description="Outcome reported by extended access")
    resolved_url: str | None = Field(default=None, description="URL when status is resolved_url")
    local_file: LocalFileSpec | None = Field(default=None, description="File when local_file")
    cookies: tuple[SessionCookie, ...] = Field(default=(), description="Session cookies")
    request_headers: tuple[tuple[str, str], ...] = Field(default=(), description="Extra headers")
    detail: str = Field(description="Human-readable status detail without secrets")

    @field_validator("request_headers")
    @classmethod
    def _validate_request_headers(
        cls, headers: tuple[tuple[str, str], ...]
    ) -> tuple[tuple[str, str], ...]:
        for name, header_value in headers:
            if name.strip().lower() not in ALLOWED_EXTENDED_HEADERS:
                raise StagingContractError.disallowed_header(name)
            if _has_control_chars(name) or _has_control_chars(header_value):
                raise StagingContractError.control_characters("request_headers")
        return headers

    @model_validator(mode="after")
    def _validate_local_file_presence(self) -> Self:
        expect_file = self.status == "local_file"
        if expect_file != (self.local_file is not None):
            raise StagingContractError.local_file_mismatch(expected_present=expect_file)
        return self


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
