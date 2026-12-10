import builtins
from typing import Literal, Protocol, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

from m02_runtime.contracts import LanguageCode
from m06_harvest_core.contracts import PoliteHttpClient

type WebBackendName = Literal["tavily", "exa", "searxng", "ddgs"]

__all__ = (
    "BackendQuotaExhausted",
    "CommunityProviderSettings",
    "WebBackendName",
    "WebProviderSettings",
    "WebResult",
    "WebSearchBackend",
)

MIN_PRINTABLE_ASCII: int = 32
DELETE_ASCII_CODE: int = 127
ALLOWED_SEARXNG_SCHEMES: frozenset[str] = frozenset({"http", "https"})
DEFAULT_STACK_EXCHANGE_SITES: tuple[str, ...] = ("stackoverflow", "datascience", "stats", "ai")
DEFAULT_WEB_BACKENDS: tuple[WebBackendName, ...] = ("tavily", "exa", "searxng", "ddgs")


class CommunityWebSettingsError(ValueError):
    @classmethod
    def blank_value(cls, field_name: str) -> Self:
        return cls(f"{field_name} must not be blank")

    @classmethod
    def control_characters(cls, field_name: str) -> Self:
        return cls(f"{field_name} must not contain control characters")

    @classmethod
    def invalid_url(cls, field_name: str) -> Self:
        return cls(f"{field_name} must be an http:// or https:// URL")

    @classmethod
    def boolean_number(cls, field_name: str) -> Self:
        return cls(f"{field_name} must be an integer, not true or false")


def _has_control_character(value: str) -> bool:
    return any(
        ord(character) < MIN_PRINTABLE_ASCII or ord(character) == DELETE_ASCII_CODE
        for character in value
    )


def _validate_non_blank_text(value: str, field_name: str) -> str:
    if _has_control_character(value):
        raise CommunityWebSettingsError.control_characters(field_name)
    cleaned = value.strip()
    if not cleaned:
        raise CommunityWebSettingsError.blank_value(field_name)
    return cleaned


def _validate_optional_http_url(value: str, field_name: str) -> str:
    if _has_control_character(value):
        raise CommunityWebSettingsError.control_characters(field_name)
    cleaned = value.strip()
    if not cleaned:
        return ""
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in ALLOWED_SEARXNG_SCHEMES or not parsed.netloc:
        raise CommunityWebSettingsError.invalid_url(field_name)
    return cleaned


class CommunityProviderSettings(BaseModel, frozen=True, extra="forbid"):
    reddit_client_id_secret: str = Field(
        default="RAG_FORGE_REDDIT_CLIENT_ID",
        description="Name of the key in config/secrets.env holding the Reddit client id",
    )
    reddit_client_secret_secret: str = Field(
        default="RAG_FORGE_REDDIT_CLIENT_SECRET",
        description="Name of the key in config/secrets.env holding the Reddit client secret",
    )
    stack_exchange_key_secret: str = Field(
        default="RAG_FORGE_STACK_EXCHANGE_KEY",
        description="Name of the key in config/secrets.env holding the Stack Exchange API key",
    )
    stack_exchange_sites: tuple[str, ...] = Field(
        default=DEFAULT_STACK_EXCHANGE_SITES,
        description="English Stack Exchange site slugs searched by StackExchangeProvider",
    )
    wikipedia_enabled: bool = Field(
        default=True,
        description="Whether Wikipedia search is enabled for chosen languages",
    )

    @field_validator("reddit_client_id_secret")
    @classmethod
    def _check_reddit_id_secret(cls, value: str) -> str:
        return _validate_non_blank_text(value, "reddit_client_id_secret")

    @field_validator("reddit_client_secret_secret")
    @classmethod
    def _check_reddit_secret_name(cls, value: str) -> str:
        return _validate_non_blank_text(value, "reddit_client_secret_secret")

    @field_validator("stack_exchange_key_secret")
    @classmethod
    def _check_stack_exchange_secret(cls, value: str) -> str:
        return _validate_non_blank_text(value, "stack_exchange_key_secret")

    @field_validator("stack_exchange_sites")
    @classmethod
    def _check_stack_exchange_sites(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(_validate_non_blank_text(site, "stack_exchange_sites") for site in value)


class WebProviderSettings(BaseModel, frozen=True, extra="forbid"):
    backends: tuple[WebBackendName, ...] = Field(
        default=DEFAULT_WEB_BACKENDS,
        description="Ordered free web-search backends tried with quota fallback",
    )
    tavily_api_key_secret: str = Field(
        default="RAG_FORGE_TAVILY_API_KEY",
        description="Name of the key in config/secrets.env holding the Tavily API key",
    )
    exa_api_key_secret: str = Field(
        default="RAG_FORGE_EXA_API_KEY",
        description="Name of the key in config/secrets.env holding the Exa API key",
    )
    searxng_url: str = Field(
        default="",
        description="Base URL of an operator-hosted SearXNG instance with JSON output enabled",
    )
    max_results_per_query: int = Field(
        default=10,
        ge=1,
        description="Maximum number of web search results requested per query",
    )
    document_query_variants: bool = Field(
        default=True,
        description="Whether to send an academic filetype:pdf query first to operator backends",
    )

    @field_validator("tavily_api_key_secret")
    @classmethod
    def _check_tavily_secret(cls, value: str) -> str:
        return _validate_non_blank_text(value, "tavily_api_key_secret")

    @field_validator("exa_api_key_secret")
    @classmethod
    def _check_exa_secret(cls, value: str) -> str:
        return _validate_non_blank_text(value, "exa_api_key_secret")

    @field_validator("searxng_url")
    @classmethod
    def _check_searxng_url(cls, value: str) -> str:
        return _validate_optional_http_url(value, "searxng_url")

    @field_validator("max_results_per_query", mode="before")
    @classmethod
    def _reject_bool_max_results(cls, value: object) -> object:
        if type(value) is bool:
            raise CommunityWebSettingsError.boolean_number("max_results_per_query")
        return value


class WebResult(BaseModel, frozen=True, extra="forbid"):
    url: str = Field(description="Result web page or document URL")
    title: str = Field(description="Title of the web search result")
    snippet: str = Field(description="Plain-text summary or snippet of the web search result")


class BackendQuotaExhausted(builtins.Exception):
    def __init__(self, backend_name: str) -> None:
        super().__init__(f"Web search backend '{backend_name}' exhausted its free quota")
        self.backend_name = backend_name


class WebSearchBackend(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def supports_operators(self) -> bool: ...

    def search(
        self,
        query: str,
        language: LanguageCode,
        max_results: int,
        http: PoliteHttpClient,
    ) -> tuple[WebResult, ...]: ...
