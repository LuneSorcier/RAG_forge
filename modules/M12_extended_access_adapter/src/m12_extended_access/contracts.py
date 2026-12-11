from typing import Annotated, Literal, Protocol, Self

from pydantic import BaseModel, BeforeValidator, Field, model_validator

from m02_runtime.contracts import CanonicalSourceId

__all__ = (
    "DEFAULT_MIRRORS_FILE",
    "ENDPOINT_WARNING",
    "MAX_CONSECUTIVE_FAILURES",
    "MODULE_ID",
    "AdapterSelectors",
    "EndpointHealthReport",
    "EndpointStatus",
    "ExtendedSourceEntry",
    "ExtendedSourcesConfig",
    "HandoffAction",
    "HandoffDecision",
    "HandoffNotice",
    "InstallReport",
    "OperatorHandoff",
    "RequestDelayRange",
    "SelectorManifest",
    "SupportedIdentifier",
)

type SupportedIdentifier = Literal["doi", "isbn", "title"]
type HandoffAction = Literal["done", "skip", "timed_out"]
type EndpointStatus = Literal[
    "skipped_unconfigured",
    "healthy",
    "rotated_healthy",
    "degraded_unavailable",
    "invalid_selectors",
]


class ContractValueError(ValueError):
    @classmethod
    def boolean(cls) -> Self:
        return cls("a boolean is not a number")

    @classmethod
    def blank(cls) -> Self:
        return cls("the value must not be blank")

    @classmethod
    def inverted(cls) -> Self:
        return cls("request_delay_seconds.min must not exceed max")


def _reject_bool(value: object) -> object:
    if isinstance(value, bool):
        raise ContractValueError.boolean()
    return value


def _reject_blank(value: object) -> object:
    if isinstance(value, str) and not value.strip():
        raise ContractValueError.blank()
    return value


type NumberInput = Annotated[float, BeforeValidator(_reject_bool)]
type WholeInput = Annotated[int, BeforeValidator(_reject_bool)]
type TextInput = Annotated[str, BeforeValidator(_reject_blank)]

MODULE_ID: str = "M12"
ENDPOINT_WARNING: str = "Check config/extended_sources_config.yaml"
MAX_CONSECUTIVE_FAILURES: int = 3
DEFAULT_MIRRORS_FILE: str = "config/extended_sources_mirrors.txt"


class HandoffNotice(BaseModel, frozen=True, extra="forbid"):
    handoff_id: TextInput = Field(min_length=1, description="Unique id of this operator handoff")
    canonical_id: CanonicalSourceId = Field(description="Source the operator is helping with")
    title: str = Field(description="Title of the source being acquired")
    page_url: str = Field(description="Page shown in the visible browser that needs the operator")
    instruction: str = Field(description="Plain-language instruction shown to the operator")
    timeout_seconds: WholeInput = Field(
        ge=1, description="Seconds the operator has before timing out"
    )


class HandoffDecision(BaseModel, frozen=True, extra="forbid"):
    action: HandoffAction = Field(description="Operator answer: done, skip or timed_out")


class OperatorHandoff(Protocol):
    def request(self, notice: HandoffNotice) -> HandoffDecision: ...


class RequestDelayRange(BaseModel, frozen=True, extra="forbid"):
    min: NumberInput = Field(ge=0.0, allow_inf_nan=False, description="Shortest jittered delay")
    max: NumberInput = Field(ge=0.0, allow_inf_nan=False, description="Longest jittered delay")

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.min > self.max:
            raise ContractValueError.inverted()
        return self


class ExtendedSourceEntry(BaseModel, frozen=True, extra="forbid"):
    enabled: bool = Field(description="Whether the operator turned this source on")
    adapter: TextInput = Field(
        min_length=1, description="Name of the selector block in selectors.yaml"
    )
    base_url: str = Field(description="Primary endpoint address chosen by the operator")
    fallback_urls: tuple[str, ...] = Field(
        default=(), description="Backup endpoint addresses tried after base_url"
    )
    supported_identifiers: tuple[SupportedIdentifier, ...] = Field(
        description="Identifiers this source can search by, in preference order"
    )


class ExtendedSourcesConfig(BaseModel, frozen=True, extra="forbid"):
    schema_version: str = Field(description="Version of the extended sources file format")
    enabled: bool = Field(description="Master switch for extended access")
    request_delay_seconds: RequestDelayRange = Field(
        description="Jittered pause range between browser navigations"
    )
    health_check_timeout_seconds: WholeInput = Field(
        ge=1, description="Seconds allowed for each endpoint probe and page action"
    )
    human_handoff_timeout_seconds: WholeInput = Field(
        ge=1, description="Seconds the operator has to answer a handoff"
    )
    mirrors_file: str = Field(
        default=DEFAULT_MIRRORS_FILE, description="Mirror list file inside the config folder"
    )
    sources: dict[str, ExtendedSourceEntry] = Field(
        description="Operator-defined sources in the order they are tried"
    )


class AdapterSelectors(BaseModel, frozen=True, extra="forbid"):
    download_link: TextInput = Field(
        min_length=1, description="Selector of the final download element"
    )
    search_input: str | None = Field(default=None, description="Selector of the search box")
    submit_button: str | None = Field(default=None, description="Selector of the search button")
    result_items: str | None = Field(default=None, description="Selector of result links")
    mirror_links: str | None = Field(default=None, description="Selector of mirror links")
    challenge_indicators: tuple[str, ...] = Field(
        default=(), description="Selectors that reveal a sign-in or human check"
    )


class SelectorManifest(BaseModel, frozen=True, extra="forbid"):
    version: str = Field(description="Version label of the selector manifest")
    adapters: dict[str, AdapterSelectors] = Field(description="Page patterns by adapter name")


class EndpointHealthReport(BaseModel, frozen=True, extra="forbid"):
    source_name: str = Field(description="Source key under sources:")
    configured_url: str | None = Field(default=None, description="The source's base_url")
    active_url: str | None = Field(default=None, description="First endpoint that answered")
    status: EndpointStatus = Field(description="Health verdict of the source")
    http_status: WholeInput | None = Field(
        default=None, description="HTTP status of the last probe"
    )
    warning_message: str | None = Field(default=None, description="Operator-facing warning")


class InstallReport(BaseModel, frozen=True, extra="forbid"):
    ok: bool = Field(description="Whether the browser installation succeeded")
    detail: str = Field(description="Plain-language result of the installation")
