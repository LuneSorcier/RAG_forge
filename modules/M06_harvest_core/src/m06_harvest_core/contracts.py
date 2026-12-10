import builtins
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from m02_runtime.contracts import JsonValue, LanguageCode, SourceKind

type FixtureKind = Literal["live", "record", "replay"]

__all__ = (
    "DiscoveredCandidate",
    "FixtureKind",
    "FixtureMode",
    "HarvestBatch",
    "HarvestProvider",
    "HarvestQuery",
    "HarvestSettings",
    "JsonValue",
    "LanguageCode",
    "LanguageQueries",
    "OpenAccessLocator",
    "PoliteHttpClient",
    "ProviderHttpError",
    "ProviderNotConfigured",
    "ProviderRateLimited",
    "ProviderResponseInvalid",
    "ProviderStatus",
    "ProviderTimeout",
    "SourceKind",
)


class FixtureMode(BaseModel, frozen=True, extra="forbid"):
    kind: FixtureKind = Field(description="Fixture mode: live, record, or replay")
    directory: Path | None = Field(
        default=None,
        description="Fixture root directory, required for record and replay modes",
    )


class LanguageQueries(BaseModel, frozen=True, extra="forbid"):
    language: LanguageCode = Field(description="ISO 639-1 code for these queries")
    academic_queries: tuple[str, ...] = Field(
        description="Academic search queries in this language"
    )
    book_queries: tuple[str, ...] = Field(description="Book search queries in this language")
    web_queries: tuple[str, ...] = Field(description="Web search queries in this language")


class HarvestQuery(BaseModel, frozen=True, extra="forbid"):
    topic_slug: str = Field(description="Filesystem-safe topic slug derived from the prompt")
    language_queries: tuple[LanguageQueries, ...] = Field(
        description="Native-language query sets to harvest"
    )
    max_candidates_per_provider_language: int = Field(
        ge=1,
        description="Maximum candidates returned by a provider for one language",
    )


class HarvestSettings(BaseModel, frozen=True, extra="forbid"):
    contact_email: str = Field(
        default="",
        description="Contact email sent in the harvest user agent",
    )
    request_timeout_seconds: float = Field(
        default=10.0,
        ge=0.0,
        description="Read timeout for one HTTP request in seconds",
    )
    per_host_min_interval_seconds: float = Field(
        default=1.0,
        ge=0.0,
        description="Minimum seconds between two requests to the same host",
    )
    max_retries: int = Field(
        default=3,
        ge=0,
        description="Maximum retries for a 429 or 503 response",
    )
    retry_after_cap_seconds: float = Field(
        default=60.0,
        ge=0.0,
        description="Maximum seconds waited for a Retry-After header",
    )
    max_candidates_per_provider_language: int = Field(
        default=10,
        ge=1,
        description="Maximum candidates per provider per language",
    )


class PoliteHttpClient(Protocol):
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue: ...

    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str: ...

    def post_json(
        self,
        url: str,
        body: Mapping[str, JsonValue],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue: ...

    def post_form(
        self,
        url: str,
        form: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue: ...


class DiscoveredCandidate(BaseModel, frozen=True, extra="forbid"):
    provider_name: str = Field(description="Name of the provider that found the candidate")
    provider_priority_rank: int = Field(
        description="Priority rank of the provider that found the candidate"
    )
    source_kind: SourceKind = Field(description="Kind of the discovered source")
    title: str = Field(description="Title of the discovered work")
    authors: tuple[str, ...] = Field(description="Authors of the discovered work")
    publication_year: int | None = Field(
        description="Publication year of the discovered work",
    )
    doi: str | None = Field(description="DOI of the discovered work")
    isbn: str | None = Field(description="ISBN of the discovered work")
    arxiv_id: str | None = Field(description="arXiv id of the discovered work")
    landing_url: str = Field(description="Landing page URL of the discovered work")
    open_download_urls: tuple[str, ...] = Field(
        description="Open download URLs for the discovered work"
    )
    abstract_or_snippet: str = Field(description="Abstract or snippet text of the discovered work")
    license_label: str | None = Field(
        description="License label of the discovered work",
    )
    language: LanguageCode | None = Field(
        description="Language of the discovered work, or unknown",
    )
    language_from_record: bool = Field(
        description="True when the language came from the provider record",
    )


class ProviderStatus(BaseModel, frozen=True, extra="forbid"):
    provider_name: str = Field(description="Name of the provider")
    status: Literal["ok", "rate_limited", "timeout", "error", "skipped_unconfigured"] = Field(
        description="Outcome of running the provider"
    )
    candidate_count: int = Field(
        description="Number of candidates returned by the provider",
    )
    message: str | None = Field(
        default=None,
        description="Human-readable outcome message",
    )


class HarvestBatch(BaseModel, frozen=True, extra="forbid"):
    topic_slug: str = Field(description="Topic slug of the harvest run")
    candidates: tuple[DiscoveredCandidate, ...] = Field(
        description="All candidates returned by every provider"
    )
    provider_statuses: tuple[ProviderStatus, ...] = Field(
        description="Outcome status for every provider"
    )


class HarvestProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def source_kinds(self) -> tuple[SourceKind, ...]: ...

    @property
    def priority_rank(self) -> int: ...

    @property
    def supported_languages(self) -> frozenset[LanguageCode] | None: ...

    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]: ...


class OpenAccessLocator(Protocol):
    def locate(self, doi: str, http: PoliteHttpClient) -> tuple[str, ...]: ...


class ProviderNotConfigured(builtins.Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ProviderRateLimited(builtins.Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ProviderTimeout(builtins.Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ProviderResponseInvalid(builtins.Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ProviderHttpError(builtins.Exception):
    def __init__(self, status_code: int, url: str) -> None:
        super().__init__(f"HTTP {status_code} from {url}")
        self.status_code = status_code
        self.url = url
        self.message = f"HTTP {status_code} from {url}"
