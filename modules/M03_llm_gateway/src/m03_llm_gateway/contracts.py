import builtins
from typing import Protocol, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

__all__ = (
    "CompletionRequest",
    "CompletionResult",
    "LlmGateway",
    "LlmInvalidOutput",
    "LlmSettings",
    "LlmUnavailable",
)

ALLOWED_URL_SCHEMES: frozenset[str] = frozenset({"http", "https"})
MIN_PRINTABLE_ASCII: int = 32
MIN_PORT: int = 1


def _has_control_chars(text: str) -> bool:
    return any(ord(char) < MIN_PRINTABLE_ASCII for char in text)


class LlmSettingsError(ValueError):
    @classmethod
    def blank_field(cls, field_name: str) -> Self:
        return cls(f"{field_name} must not be blank")

    @classmethod
    def invalid_scheme(cls) -> Self:
        return cls("base_url must start with http:// or https://")

    @classmethod
    def whitespace_in_url(cls) -> Self:
        return cls("base_url must not contain whitespace")

    @classmethod
    def missing_host(cls) -> Self:
        return cls("base_url must include a host")

    @classmethod
    def invalid_port(cls) -> Self:
        return cls("base_url port is invalid")

    @classmethod
    def control_characters(cls, field_name: str) -> Self:
        return cls(f"{field_name} must not contain control characters")

    @classmethod
    def boolean_numeric(cls) -> Self:
        return cls("numeric setting must not be a boolean")

    @classmethod
    def boolean_not_allowed(cls, field_name: str) -> Self:
        return cls(f"{field_name} must not be a boolean")


class LlmSettings(BaseModel, frozen=True, extra="forbid"):
    base_url: str = Field(
        default="http://127.0.0.1:11434/v1",
        min_length=1,
        description="OpenAI-compatible base URL (Ollama /v1, OpenAI, Gemini or OpenRouter)",
    )
    model: str = Field(
        default="qwen2.5:14b",
        min_length=1,
        description="Model identifier requested from the OpenAI-compatible endpoint",
    )
    api_key_secret: str = Field(
        default="RAG_FORGE_LLM_API_KEY",
        description="Name of the key in config/secrets.env holding the API key",
    )
    timeout_seconds: int = Field(
        default=120,
        ge=1,
        description="Maximum seconds to wait for a completion response",
    )
    max_attempts: int = Field(
        default=3,
        ge=1,
        description="Total structured-output attempts including the first try",
    )
    min_request_interval_seconds: float = Field(
        default=0.0,
        ge=0.0,
        allow_inf_nan=False,
        description="Minimum seconds between consecutive LLM requests; 0 disables pacing",
    )

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise LlmSettingsError.blank_field("base_url")
        if _has_control_chars(cleaned) or any(char.isspace() for char in cleaned):
            raise LlmSettingsError.whitespace_in_url()
        parsed = urlsplit(cleaned)
        if parsed.scheme.lower() not in ALLOWED_URL_SCHEMES:
            raise LlmSettingsError.invalid_scheme()
        if not parsed.hostname:
            raise LlmSettingsError.missing_host()
        try:
            port = parsed.port
        except ValueError as err:
            raise LlmSettingsError.invalid_port() from err
        if port is not None and port < MIN_PORT:
            raise LlmSettingsError.invalid_port()
        return cleaned

    @field_validator("model")
    @classmethod
    def _validate_model(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise LlmSettingsError.blank_field("model")
        if _has_control_chars(cleaned):
            raise LlmSettingsError.control_characters("model")
        return cleaned

    @field_validator("api_key_secret")
    @classmethod
    def _validate_api_key_secret(cls, value: str) -> str:
        if _has_control_chars(value):
            raise LlmSettingsError.control_characters("api_key_secret")
        return value.strip()

    @field_validator(
        "timeout_seconds",
        "max_attempts",
        "min_request_interval_seconds",
        mode="before",
    )
    @classmethod
    def _reject_bool_ints(cls, value: object) -> object:
        if isinstance(value, bool):
            raise LlmSettingsError.boolean_numeric()
        return value


class CompletionRequest(BaseModel, frozen=True, extra="forbid"):
    system_prompt: str = Field(description="System instruction before the appended JSON schema")
    user_prompt: str = Field(description="User message sent to the language model")
    temperature: float = Field(
        default=0.0,
        ge=0.0,
        le=2.0,
        allow_inf_nan=False,
        description="Sampling temperature passed to the language model",
    )

    @field_validator("temperature", mode="before")
    @classmethod
    def _reject_bool_temperature(cls, value: object) -> object:
        if isinstance(value, bool):
            raise LlmSettingsError.boolean_not_allowed("temperature")
        return value


class CompletionResult[T: BaseModel](BaseModel, frozen=True, extra="forbid"):
    value: T = Field(description="Validated structured response matching the requested model")
    model: str = Field(description="Model identifier reported by the service")
    attempts_used: int = Field(ge=1, description="Number of attempts taken to obtain valid JSON")


class LlmUnavailable(builtins.Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    @classmethod
    def unreachable(cls) -> Self:
        return cls("AI service not reachable")


class LlmInvalidOutput(builtins.Exception):
    def __init__(self, message: str, attempts_used: int) -> None:
        super().__init__(message)
        self.message = message
        self.attempts_used = attempts_used

    @classmethod
    def after_attempts(cls, attempts_used: int) -> Self:
        unit = "attempt" if attempts_used == 1 else "attempts"
        return cls(
            f"AI service returned invalid output after {attempts_used} {unit}",
            attempts_used,
        )


class LlmGateway(Protocol):
    def complete[T: BaseModel](
        self,
        request: CompletionRequest,
        response_model: type[T],
    ) -> CompletionResult[T]: ...

    def ping(self) -> bool: ...
