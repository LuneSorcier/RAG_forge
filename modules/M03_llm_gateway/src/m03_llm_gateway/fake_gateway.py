from typing import Self, override

from pydantic import BaseModel

from m03_llm_gateway.contracts import (
    CompletionRequest,
    CompletionResult,
    LlmGateway,
    LlmUnavailable,
)
from m03_llm_gateway.structured import (
    PromptMessage,
    RawReply,
    run_structured_completion,
    validate_max_attempts,
)

DEFAULT_FAKE_MODEL: str = "fake-llm"
DEFAULT_MAX_ATTEMPTS: int = 3


class FakeGatewayConfigError(ValueError):
    @classmethod
    def blank_model(cls) -> Self:
        return cls("model must not be blank")


class FakeLlmGateway(LlmGateway):
    def __init__(
        self,
        answers: tuple[str, ...] = (),
        *,
        model: str = DEFAULT_FAKE_MODEL,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        reachable: bool | None = None,
    ) -> None:
        validate_max_attempts(max_attempts)
        cleaned_model = model.strip()
        if not cleaned_model:
            raise FakeGatewayConfigError.blank_model()
        self._answers = tuple(answers)
        self._cursor = 0
        self._model = cleaned_model
        self._max_attempts = max_attempts
        self._reachable = bool(self._answers) if reachable is None else reachable
        self._recorded_prompts: list[tuple[str, str]] = []

    @property
    def recorded_prompts(self) -> tuple[tuple[str, str], ...]:
        return tuple(self._recorded_prompts)

    @override
    def complete[T: BaseModel](
        self,
        request: CompletionRequest,
        response_model: type[T],
    ) -> CompletionResult[T]:
        if not self._reachable:
            raise LlmUnavailable.unreachable()
        return run_structured_completion(
            request,
            response_model,
            self._max_attempts,
            self._next_reply,
        )

    @override
    def ping(self) -> bool:
        return self._reachable

    def _next_reply(
        self,
        messages: tuple[PromptMessage, ...],
        temperature: float,
    ) -> RawReply:
        _ = temperature
        system_text = messages[0].content if messages else ""
        user_text = messages[1].content if len(messages) > 1 else ""
        self._recorded_prompts.append((system_text, user_text))
        if self._cursor >= len(self._answers):
            raise LlmUnavailable.unreachable()
        reply = self._answers[self._cursor]
        self._cursor += 1
        return RawReply(content=reply, model=self._model)
