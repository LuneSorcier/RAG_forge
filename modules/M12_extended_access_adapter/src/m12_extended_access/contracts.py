import builtins
from collections.abc import Callable, Sequence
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
    "TelegramApiError",
    "TelegramAuthClientFactory",
    "TelegramAuthClientProtocol",
    "TelegramProbeOutcome",
    "TelegramSettingsManagerProtocol",
    "TelegramSourceError",
    "TelegramStateSnapshot",
    "TelegramTargetView",
    "TelegramTestResult",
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
type TelegramConnectionStatus = Literal["not_configured", "logged_in", "session_invalid"]
type TelegramKindName = Literal["bot", "group"]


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
    timeout_seconds: WholeInput = Field(ge=1, description="Seconds before handoff times out")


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
    adapter: TextInput = Field(min_length=1, description="Adapter name or selector block")
    base_url: str = Field(description="Primary endpoint address chosen by the operator")
    fallback_urls: tuple[str, ...] = Field(default=(), description="Backup endpoint addresses")
    supported_identifiers: tuple[SupportedIdentifier, ...] = Field(
        description="Identifiers this source can search by, in preference order"
    )
    best_effort: bool = Field(default=False, description="Non-blocking best-effort fallback flag")


class ExtendedSourcesConfig(BaseModel, frozen=True, extra="forbid"):
    schema_version: str = Field(description="Version of the extended sources file format")
    enabled: bool = Field(description="Master switch for extended access")
    request_delay_seconds: RequestDelayRange = Field(description="Jittered pause range")
    health_check_timeout_seconds: WholeInput = Field(ge=1, description="Timeout per probe")
    human_handoff_timeout_seconds: WholeInput = Field(ge=1, description="Handoff timeout")
    mirrors_file: str = Field(default=DEFAULT_MIRRORS_FILE, description="Mirror list file")
    sources: dict[str, ExtendedSourceEntry] = Field(description="Operator-defined sources")


class AdapterSelectors(BaseModel, frozen=True, extra="forbid"):
    download_link: TextInput = Field(min_length=1, description="Final download element selector")
    search_input: str | None = Field(default=None, description="Selector of the search box")
    submit_button: str | None = Field(default=None, description="Selector of the search button")
    result_items: str | None = Field(default=None, description="Selector of result links")
    mirror_links: str | None = Field(default=None, description="Selector of mirror links")
    challenge_indicators: tuple[str, ...] = Field(default=(), description="Challenge selectors")


class SelectorManifest(BaseModel, frozen=True, extra="forbid"):
    version: str = Field(description="Version label of the selector manifest")
    adapters: dict[str, AdapterSelectors] = Field(description="Page patterns by adapter name")


class EndpointHealthReport(BaseModel, frozen=True, extra="forbid"):
    source_name: str = Field(description="Source key under sources:")
    configured_url: str | None = Field(default=None, description="The source's base_url")
    active_url: str | None = Field(default=None, description="First endpoint that answered")
    status: EndpointStatus = Field(description="Health verdict of the source")
    http_status: WholeInput | None = Field(default=None, description="HTTP status of last probe")
    warning_message: str | None = Field(default=None, description="Operator-facing warning")


class InstallReport(BaseModel, frozen=True, extra="forbid"):
    ok: bool = Field(description="Whether the browser installation succeeded")
    detail: str = Field(description="Plain-language result of the installation")


class TelegramSourceError(builtins.Exception):
    pass


class TelegramTargetView(BaseModel, frozen=True, extra="forbid"):
    handle: str = Field(description="Normalized Telegram handle or group ID")
    kind: TelegramKindName = Field(default="bot", description="Target chat kind")
    enabled: bool = Field(default=True, description="Whether target is enabled")


class TelegramStateSnapshot(BaseModel, frozen=True, extra="forbid"):
    status: TelegramConnectionStatus = Field(description="Current connection status")
    masked_phone: str | None = Field(default=None, description="Masked E.164 phone number")
    logged_in_at: str | None = Field(default=None, description="UTC ISO login timestamp")
    session_fingerprint: str | None = Field(default=None, description="SHA-256 session prefix")
    api_id: int | None = Field(default=None, description="Stored Telegram API ID")
    has_api_hash: bool = Field(default=False, description="Whether API hash is stored")
    targets: tuple[TelegramTargetView, ...] = Field(default=(), description="Configured targets")
    supported_identifiers: tuple[SupportedIdentifier, ...] = Field(
        default=("doi", "isbn", "title"), description="Enabled identifier kinds"
    )
    enabled: bool = Field(default=False, description="Whether Telegram fallback is enabled")
    has_valid_session: bool = Field(default=False, description="Whether a session is present")
    last_test_ok: bool = Field(default=False, description="Whether the last live test succeeded")


class TelegramProbeOutcome(BaseModel, frozen=True, extra="forbid"):
    ok: bool = Field(description="Whether the probe succeeded")
    status: str = Field(description="Exact status message")
    display_name: str | None = Field(default=None, description="Resolved target display name")


class TelegramTestResult(BaseModel, frozen=True, extra="forbid"):
    ok: bool = Field(description="Whether the test succeeded")
    status: str = Field(description="Exact test status string")
    latency_ms: int = Field(ge=0, description="Measured round-trip latency in ms")
    display_name: str | None = Field(default=None, description="Resolved target display name")
    cooldown_seconds: int = Field(default=15, ge=0, description="Cooldown between tests")


class TelegramApiError(builtins.Exception):
    def __init__(
        self,
        status_code: int,
        message: str,
        *,
        field_errors: tuple[tuple[str, str], ...] = (),
        extra: tuple[tuple[str, int | bool], ...] = (),
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.field_errors = field_errors
        self.extra = extra


class TelegramAuthClientProtocol(Protocol):
    async def connect(self) -> None: ...
    async def disconnect(self) -> None: ...
    async def is_user_authorized(self) -> bool: ...
    async def send_code_request(self, phone: str) -> str: ...
    async def sign_in_code(self, phone: str, code: str, phone_code_hash: str) -> str: ...
    async def sign_in_password(self, password: str) -> str: ...
    def export_session(self) -> str: ...
    async def probe_target(
        self, handle: str, kind: str, timeout_seconds: float
    ) -> TelegramProbeOutcome: ...


type TelegramAuthClientFactory = Callable[[int, str, str | None], TelegramAuthClientProtocol]


class TelegramSettingsManagerProtocol(Protocol):
    def get_state(self) -> TelegramStateSnapshot: ...
    async def send_code(
        self, api_id: object, api_hash: str | None, phone: str
    ) -> dict[str, object]: ...
    async def verify(self, code: str | None, password: str | None) -> dict[str, object]: ...
    async def sign_out(self) -> TelegramStateSnapshot: ...
    async def test_connection(
        self, targets: Sequence[dict[str, object]] | None
    ) -> TelegramTestResult: ...
    async def save(
        self,
        *,
        enabled: bool,
        targets: Sequence[dict[str, object]],
        supported_identifiers: Sequence[str],
    ) -> dict[str, object]: ...
