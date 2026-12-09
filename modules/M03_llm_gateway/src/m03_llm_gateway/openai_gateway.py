from typing import Self, override
from urllib.parse import urlsplit

from openai import APIStatusError, OpenAI, OpenAIError, Timeout
from openai.types.chat import ChatCompletion, ChatCompletionMessage, ChatCompletionMessageParam
from pydantic import BaseModel, SecretStr

from m02_runtime.api import CancelToken, RunLogger, RuntimeContext
from m03_llm_gateway.contracts import (
    CompletionRequest,
    CompletionResult,
    LlmGateway,
    LlmSettings,
    LlmUnavailable,
)
from m03_llm_gateway.structured import (
    AttemptHooks,
    PromptMessage,
    RawReply,
    run_structured_completion,
)

MODULE_ID: str = "M03"
LOCAL_NO_AUTH_PLACEHOLDER: str = "ollama"
CONNECT_TIMEOUT_SECONDS: float = 4.0
PING_TIMEOUT_SECONDS: float = 4.0
HTTP_OK_MIN: int = 200
HTTP_OK_MAX: int = 300


def _to_openai_message(message: PromptMessage) -> ChatCompletionMessageParam:
    if message.role == "system":
        return {"role": "system", "content": message.content}
    if message.role == "assistant":
        return {"role": "assistant", "content": message.content}
    return {"role": "user", "content": message.content}


def _safe_log_url(base_url: str) -> str:
    parsed = urlsplit(base_url)
    host = parsed.hostname or ""
    host_part = f"[{host}]" if ":" in host else host
    port_part = f":{parsed.port}" if parsed.port is not None else ""
    if parsed.scheme and host_part:
        return f"{parsed.scheme}://{host_part}{port_part}{parsed.path}"
    return parsed.path


def _extract_secret(api_key: SecretStr | None) -> str | None:
    if api_key is None:
        return None
    raw = api_key.get_secret_value().strip()
    return raw if raw else None


def _build_client(settings: LlmSettings, raw_secret: str | None) -> OpenAI:
    total_timeout = float(settings.timeout_seconds)
    connect_timeout = min(total_timeout, CONNECT_TIMEOUT_SECONDS)
    credential = raw_secret if raw_secret is not None else LOCAL_NO_AUTH_PLACEHOLDER
    client = OpenAI(
        base_url=settings.base_url,
        api_key=credential,
        timeout=Timeout(total_timeout, connect=connect_timeout),
        max_retries=0,
    )
    client.organization = None
    client.project = None
    return client


def _error_status_code(error: Exception) -> int | None:
    if isinstance(error, APIStatusError):
        return error.status_code
    return None


class OpenAiCompatibleGateway(LlmGateway):
    def __init__(
        self,
        settings: LlmSettings,
        api_key: SecretStr | None,
        logger: RunLogger,
        cancel: CancelToken | None = None,
    ) -> None:
        self._settings = settings
        self._safe_base_url = _safe_log_url(settings.base_url)
        self._logger = logger
        self._cancel = cancel
        raw_secret = _extract_secret(api_key)
        if raw_secret is not None:
            self._logger.redact_value(raw_secret)
        self._client = _build_client(settings, raw_secret)

    def __repr__(self) -> str:
        return (
            f"OpenAiCompatibleGateway(base_url={self._safe_base_url!r}, "
            f"model={self._settings.model!r})"
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        _ = args
        self.close()

    def close(self) -> None:
        self._client.close()

    @override
    def complete[T: BaseModel](
        self,
        request: CompletionRequest,
        response_model: type[T],
    ) -> CompletionResult[T]:
        hooks = self._build_hooks(response_model.__name__)
        return run_structured_completion(
            request,
            response_model,
            self._settings.max_attempts,
            self._request_reply,
            hooks,
        )

    @override
    def ping(self) -> bool:
        ping_limit = min(float(self._settings.timeout_seconds), PING_TIMEOUT_SECONDS)
        ping_timeout = Timeout(ping_limit, connect=min(ping_limit, CONNECT_TIMEOUT_SECONDS))
        try:
            response = self._client.models.with_raw_response.list(timeout=ping_timeout)
        except (OpenAIError, OSError, ValueError) as error:
            self._logger.event(
                MODULE_ID,
                "WARNING",
                "llm_ping_failed",
                {
                    "base_url": self._safe_base_url,
                    "error_kind": type(error).__name__,
                    "status_code": _error_status_code(error),
                },
            )
            return False
        reachable = HTTP_OK_MIN <= response.status_code < HTTP_OK_MAX
        self._logger.event(
            MODULE_ID,
            "INFO" if reachable else "WARNING",
            "llm_ping",
            {
                "base_url": self._safe_base_url,
                "reachable": reachable,
                "status_code": response.status_code,
            },
        )
        return reachable

    def _build_hooks(self, response_model_name: str) -> AttemptHooks:
        return AttemptHooks(
            before_attempt=self._before_attempt,
            on_invalid_attempt=self._log_invalid_attempt,
            on_exhausted=self._log_exhausted,
            on_success=lambda attempts, model: self._logger.event(
                MODULE_ID,
                "INFO",
                "llm_completion_ok",
                {
                    "model": model,
                    "attempts_used": attempts,
                    "response_model": response_model_name,
                },
            ),
        )

    def _before_attempt(self, attempt: int) -> None:
        _ = attempt
        if self._cancel is not None:
            self._cancel.raise_if_cancelled()

    def _log_invalid_attempt(self, attempt: int, summary: str) -> None:
        self._logger.event(
            MODULE_ID,
            "WARNING",
            "llm_invalid_output_attempt",
            {
                "model": self._settings.model,
                "attempt": attempt,
                "max_attempts": self._settings.max_attempts,
                "error_summary": summary,
            },
        )

    def _log_exhausted(self, attempts_used: int) -> None:
        self._logger.event(
            MODULE_ID,
            "ERROR",
            "llm_invalid_output",
            {"model": self._settings.model, "attempts_used": attempts_used},
        )

    def _log_unavailable(self, error_kind: str, status_code: int | None) -> None:
        self._logger.event(
            MODULE_ID,
            "ERROR",
            "llm_unavailable",
            {
                "base_url": self._safe_base_url,
                "model": self._settings.model,
                "error_kind": error_kind,
                "status_code": status_code,
            },
        )

    def _request_reply(
        self,
        messages: tuple[PromptMessage, ...],
        temperature: float,
    ) -> RawReply:
        openai_messages = [_to_openai_message(item) for item in messages]
        completion: object = None
        failed = False
        try:
            completion = self._client.chat.completions.create(
                model=self._settings.model,
                messages=openai_messages,
                temperature=temperature,
            )
        except (OpenAIError, OSError, ValueError) as error:
            self._log_unavailable(type(error).__name__, _error_status_code(error))
            failed = True
        if failed:
            raise LlmUnavailable.unreachable()
        if not isinstance(completion, ChatCompletion):
            self._log_unavailable(type(completion).__name__, None)
            raise LlmUnavailable.unreachable()
        choices = completion.choices or []
        first_choice = choices[0] if choices else None
        raw_message: object = first_choice.message if first_choice is not None else None
        content = raw_message.content if isinstance(raw_message, ChatCompletionMessage) else None
        used_model = completion.model or self._settings.model
        return RawReply(content=content or "", model=used_model)


def build_gateway(context: RuntimeContext) -> LlmGateway:
    settings = context.section("llm", LlmSettings)
    api_key = context.secret(settings.api_key_secret)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "gateway_built",
        {
            "base_url": _safe_log_url(settings.base_url),
            "model": settings.model,
            "timeout_seconds": settings.timeout_seconds,
            "max_attempts": settings.max_attempts,
            "api_key_present": _extract_secret(api_key) is not None,
        },
    )
    return OpenAiCompatibleGateway(
        settings=settings,
        api_key=api_key,
        logger=context.logger,
        cancel=context.cancel,
    )
