import time
from typing import Self, override

from openai import APIStatusError, OpenAIError, Timeout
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
from m03_llm_gateway.transport import (
    CONNECT_TIMEOUT_SECONDS,
    MAX_TRANSIENT_RETRIES,
    PING_TIMEOUT_SECONDS,
    TRANSIENT_BACKOFF_SECONDS,
    TRANSIENT_STATUS_CODES,
    build_openai_client,
    error_detail,
    error_status_code,
    extract_secret,
    safe_log_url,
    to_openai_message,
)

MODULE_ID: str = "M03"


class OpenAiCompatibleGateway(LlmGateway):
    def __init__(
        self,
        settings: LlmSettings,
        api_key: SecretStr | None,
        logger: RunLogger,
        cancel: CancelToken | None = None,
    ) -> None:
        self._settings = settings
        self._safe_base_url = safe_log_url(settings.base_url)
        self._logger = logger
        self._cancel = cancel
        raw_secret = extract_secret(api_key)
        if raw_secret is not None:
            self._logger.redact_value(raw_secret)
        self._client = build_openai_client(settings, raw_secret)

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
        ping_messages: list[ChatCompletionMessageParam] = [{"role": "user", "content": "ping"}]
        try:
            response = self._client.chat.completions.create(
                model=self._settings.model,
                messages=ping_messages,
                max_tokens=1,
                timeout=ping_timeout,
            )
        except (APIStatusError, OpenAIError, OSError, ValueError) as error:
            self._logger.event(
                MODULE_ID,
                "WARNING",
                "llm_ping_failed",
                {
                    "base_url": self._safe_base_url,
                    "model": self._settings.model,
                    "error_kind": type(error).__name__,
                    "status_code": error_status_code(error),
                    "error_detail": error_detail(error, self._logger),
                },
            )
            return False
        reachable = isinstance(response, ChatCompletion)
        self._logger.event(
            MODULE_ID,
            "INFO" if reachable else "WARNING",
            "llm_ping",
            {
                "base_url": self._safe_base_url,
                "model": self._settings.model,
                "reachable": reachable,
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

    def _log_unavailable(
        self,
        error_kind: str,
        status_code: int | None,
        detail: str | None = None,
    ) -> None:
        self._logger.event(
            MODULE_ID,
            "ERROR",
            "llm_unavailable",
            {
                "base_url": self._safe_base_url,
                "model": self._settings.model,
                "error_kind": error_kind,
                "status_code": status_code,
                "error_detail": detail,
            },
        )

    def _wait_transient_backoff(self, status_code: int, retry_attempt: int) -> None:
        delay = TRANSIENT_BACKOFF_SECONDS * retry_attempt
        self._logger.event(
            MODULE_ID,
            "WARNING",
            "llm_transient_retry",
            {
                "base_url": self._safe_base_url,
                "model": self._settings.model,
                "status_code": status_code,
                "retry_attempt": retry_attempt,
                "max_retries": MAX_TRANSIENT_RETRIES,
                "backoff_seconds": delay,
            },
        )
        time.sleep(delay)
        if self._cancel is not None:
            self._cancel.raise_if_cancelled()

    def _single_completion_attempt(
        self,
        openai_messages: list[ChatCompletionMessageParam],
        temperature: float,
        *,
        can_retry: bool,
    ) -> tuple[ChatCompletion | None, int | None]:
        try:
            completion: object = self._client.chat.completions.create(
                model=self._settings.model,
                messages=openai_messages,
                temperature=temperature,
            )
        except (APIStatusError, OpenAIError, OSError, ValueError) as error:
            status_code = error_status_code(error)
            if can_retry and status_code in TRANSIENT_STATUS_CODES:
                return (None, status_code)
            detail = error_detail(error, self._logger)
            self._log_unavailable(type(error).__name__, status_code, detail)
            return (None, None)
        if not isinstance(completion, ChatCompletion):
            self._log_unavailable(type(completion).__name__, None, None)
            return (None, None)
        return (completion, None)

    def _call_chat_completion(
        self,
        openai_messages: list[ChatCompletionMessageParam],
        temperature: float,
    ) -> ChatCompletion | None:
        for retry_index in range(MAX_TRANSIENT_RETRIES + 1):
            if self._cancel is not None:
                self._cancel.raise_if_cancelled()
            completion, retry_status = self._single_completion_attempt(
                openai_messages,
                temperature,
                can_retry=retry_index < MAX_TRANSIENT_RETRIES,
            )
            if completion is not None:
                return completion
            if retry_status is None:
                return None
            self._wait_transient_backoff(retry_status, retry_index + 1)
        return None

    def _request_reply(
        self,
        messages: tuple[PromptMessage, ...],
        temperature: float,
    ) -> RawReply:
        openai_messages = [to_openai_message(item) for item in messages]
        completion = self._call_chat_completion(openai_messages, temperature)
        if completion is None:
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
            "base_url": safe_log_url(settings.base_url),
            "model": settings.model,
            "timeout_seconds": settings.timeout_seconds,
            "max_attempts": settings.max_attempts,
            "api_key_present": extract_secret(api_key) is not None,
        },
    )
    return OpenAiCompatibleGateway(
        settings=settings,
        api_key=api_key,
        logger=context.logger,
        cancel=context.cancel,
    )
