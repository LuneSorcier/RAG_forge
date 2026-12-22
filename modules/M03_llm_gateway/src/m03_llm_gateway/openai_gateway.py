from dataclasses import replace
from typing import TYPE_CHECKING, Self, override

from openai import APIStatusError, OpenAIError, Timeout
from openai.types.chat import ChatCompletion, ChatCompletionMessage, ChatCompletionMessageParam
from pydantic import BaseModel, SecretStr

from m02_runtime.api import CancelToken, RunLogger, RuntimeContext, SystemClock
from m03_llm_gateway.contracts import (
    CompletionRequest,
    CompletionResult,
    LlmGateway,
    LlmSettings,
    LlmUnavailable,
)
from m03_llm_gateway.events import MODULE_ID, GatewayEventLog
from m03_llm_gateway.structured import (
    AttemptHooks,
    PromptMessage,
    RawReply,
    run_structured_completion,
)
from m03_llm_gateway.transport import (
    CONNECT_TIMEOUT_SECONDS,
    PING_TIMEOUT_SECONDS,
    TRANSIENT_STATUS_CODES,
    BackoffPolicy,
    TransientFailure,
    build_openai_client,
    compute_retry_delay,
    error_detail,
    error_retry_after,
    error_status_code,
    extract_secret,
    pacing_wait_seconds,
    safe_log_url,
    sleep_with_policy,
    to_openai_message,
)

if TYPE_CHECKING:
    from m02_runtime.contracts import Clock

__all__ = (
    "MODULE_ID",
    "OpenAiCompatibleGateway",
    "build_gateway",
)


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
        self._events = GatewayEventLog(logger, self._safe_base_url, settings)
        self._cancel = cancel
        self._backoff = BackoffPolicy()
        self._clock: Clock = SystemClock()
        self._last_request_at: float | None = None
        raw_secret = extract_secret(api_key)
        if raw_secret is not None:
            self._logger.redact_value(raw_secret)
        self._client = build_openai_client(settings, raw_secret)

    def configure_backoff(self, policy: BackoffPolicy) -> Self:
        self._backoff = policy
        if policy.clock is not None:
            self._clock = policy.clock
        return self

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
            self._events.ping_failed(
                type(error).__name__,
                error_status_code(error),
                error_detail(error, self._logger),
            )
            return False
        reachable = isinstance(response, ChatCompletion)
        self._events.ping_result(reachable=reachable)
        return reachable

    def _build_hooks(self, response_model_name: str) -> AttemptHooks:
        return AttemptHooks(
            before_attempt=self._before_attempt,
            on_invalid_attempt=self._events.invalid_attempt,
            on_exhausted=self._events.invalid_exhausted,
            on_success=lambda attempts, model: self._events.completion_ok(
                attempts, model, response_model_name
            ),
        )

    def _before_attempt(self, attempt: int) -> None:
        _ = attempt
        if self._cancel is not None:
            self._cancel.raise_if_cancelled()

    def _wait_pacing(self) -> None:
        interval = self._settings.min_request_interval_seconds
        wait_seconds = pacing_wait_seconds(interval, self._last_request_at, self._clock.monotonic())
        if wait_seconds > 0.0:
            self._events.pacing_wait(wait_seconds, interval)
            sleep_with_policy(wait_seconds, self._backoff, self._clock, self._cancel)
        self._last_request_at = self._clock.monotonic()

    def _wait_transient_backoff(self, failure: TransientFailure, retry_attempt: int) -> None:
        delay = compute_retry_delay(
            retry_attempt,
            failure.retry_after,
            self._backoff,
            self._clock.now_utc(),
        )
        self._events.transient_retry(failure.status_code, retry_attempt, delay, self._backoff)
        sleep_with_policy(delay.seconds, self._backoff, self._clock, self._cancel)

    def _single_completion_attempt(
        self,
        openai_messages: list[ChatCompletionMessageParam],
        temperature: float,
        *,
        can_retry: bool,
    ) -> tuple[ChatCompletion | None, TransientFailure | None]:
        self._wait_pacing()
        try:
            completion: object = self._client.chat.completions.create(
                model=self._settings.model,
                messages=openai_messages,
                temperature=temperature,
            )
        except (APIStatusError, OpenAIError, OSError, ValueError) as error:
            status_code = error_status_code(error)
            if can_retry and status_code in TRANSIENT_STATUS_CODES:
                return (None, TransientFailure(status_code, error_retry_after(error)))
            detail = error_detail(error, self._logger)
            self._events.unavailable(type(error).__name__, status_code, detail)
            return (None, None)
        if not isinstance(completion, ChatCompletion):
            self._events.unavailable(type(completion).__name__, None, None)
            return (None, None)
        return (completion, None)

    def _call_chat_completion(
        self,
        openai_messages: list[ChatCompletionMessageParam],
        temperature: float,
    ) -> ChatCompletion | None:
        max_retries = self._backoff.max_retries
        for retry_index in range(max_retries + 1):
            if self._cancel is not None:
                self._cancel.raise_if_cancelled()
            completion, failure = self._single_completion_attempt(
                openai_messages,
                temperature,
                can_retry=retry_index < max_retries,
            )
            if completion is not None:
                return completion
            if failure is None:
                return None
            self._wait_transient_backoff(failure, retry_index + 1)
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


def build_gateway(
    context: RuntimeContext,
    *,
    backoff_policy: BackoffPolicy | None = None,
) -> LlmGateway:
    settings = context.section("llm", LlmSettings)
    api_key = context.secret(settings.api_key_secret)
    policy = backoff_policy or BackoffPolicy(clock=context.clock)
    if policy.clock is None:
        policy = replace(policy, clock=context.clock)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "gateway_built",
        {
            "base_url": safe_log_url(settings.base_url),
            "model": settings.model,
            "timeout_seconds": settings.timeout_seconds,
            "max_attempts": settings.max_attempts,
            "min_request_interval_seconds": settings.min_request_interval_seconds,
            "api_key_present": extract_secret(api_key) is not None,
        },
    )
    gateway = OpenAiCompatibleGateway(
        settings=settings,
        api_key=api_key,
        logger=context.logger,
        cancel=context.cancel,
    )
    return gateway.configure_backoff(policy)
