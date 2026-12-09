import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Self

from pydantic import BaseModel, ValidationError

from m03_llm_gateway.contracts import CompletionRequest, CompletionResult, LlmInvalidOutput

type MessageRole = Literal["system", "user", "assistant"]
type ReplyFetcher = Callable[[tuple["PromptMessage", ...], float], "RawReply"]

CODE_FENCE_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*(`{3,}|~{3,})(?:[^\r\n`~]*\r?\n|\s*)(.*)\r?\n?[ \t]*\1\s*$",
    re.DOTALL,
)
MAX_FAILED_REPLY_CHARS: int = 1000


class InvalidMaxAttemptsError(ValueError):
    @classmethod
    def too_small(cls, value: int) -> Self:
        return cls(f"max_attempts must be at least 1, got {value}")


def validate_max_attempts(max_attempts: int) -> None:
    if isinstance(max_attempts, bool) or max_attempts < 1:
        raise InvalidMaxAttemptsError.too_small(max_attempts)


@dataclass(frozen=True)
class PromptMessage:
    role: MessageRole
    content: str


@dataclass(frozen=True)
class RawReply:
    content: str
    model: str


@dataclass(frozen=True)
class AttemptHooks:
    before_attempt: Callable[[int], None] | None = None
    on_invalid_attempt: Callable[[int, str], None] | None = None
    on_exhausted: Callable[[int], None] | None = None
    on_success: Callable[[int, str], None] | None = None


def build_schema_system_prompt(system_prompt: str, response_model: type[BaseModel]) -> str:
    schema_text = json.dumps(
        response_model.model_json_schema(),
        ensure_ascii=False,
        sort_keys=True,
    )
    instruction = f"Respond with a single JSON object matching this JSON schema:\n{schema_text}"
    if system_prompt:
        return f"{system_prompt}\n\n{instruction}"
    return instruction


def strip_code_fence(raw_text: str) -> str:
    cleaned = raw_text.lstrip("\ufeff")
    match = CODE_FENCE_PATTERN.match(cleaned)
    if match is not None:
        return match.group(2).strip()
    return cleaned.strip()


def summarize_validation_error(error: ValidationError) -> str:
    issues = error.errors()
    if not issues:
        return "invalid_json_or_schema"
    first = issues[0]
    location = ".".join(str(part) for part in first.get("loc", ()))
    kind = str(first.get("type", "validation_error"))
    return f"{location}: {kind}" if location else kind


def _build_attempt_messages(
    system_prompt: str,
    user_prompt: str,
    failed_reply: str | None,
    error_summary: str | None,
) -> tuple[PromptMessage, ...]:
    base = [
        PromptMessage(role="system", content=system_prompt),
        PromptMessage(role="user", content=user_prompt),
    ]
    if error_summary is None:
        return tuple(base)
    if failed_reply:
        base.append(PromptMessage(role="assistant", content=failed_reply[:MAX_FAILED_REPLY_CHARS]))
    correction = (
        "Your previous answer did not match the required JSON schema "
        f"({error_summary}). Return only one valid JSON object matching the schema."
    )
    base.append(PromptMessage(role="user", content=correction))
    return tuple(base)


def run_structured_completion[T: BaseModel](
    request: CompletionRequest,
    response_model: type[T],
    max_attempts: int,
    fetch_reply: ReplyFetcher,
    hooks: AttemptHooks | None = None,
) -> CompletionResult[T]:
    validate_max_attempts(max_attempts)
    active_hooks = hooks or AttemptHooks()
    system_prompt = build_schema_system_prompt(request.system_prompt, response_model)
    last_reply: str | None = None
    last_error: str | None = None
    for attempt in range(1, max_attempts + 1):
        if active_hooks.before_attempt is not None:
            active_hooks.before_attempt(attempt)
        messages = _build_attempt_messages(
            system_prompt,
            request.user_prompt,
            last_reply,
            last_error,
        )
        raw_reply = fetch_reply(messages, request.temperature)
        cleaned = strip_code_fence(raw_reply.content)
        try:
            validated = response_model.model_validate_json(cleaned)
        except ValidationError as error:
            last_reply = raw_reply.content
            last_error = summarize_validation_error(error)
            if active_hooks.on_invalid_attempt is not None:
                active_hooks.on_invalid_attempt(attempt, last_error)
            continue
        if active_hooks.on_success is not None:
            active_hooks.on_success(attempt, raw_reply.model)
        return CompletionResult(value=validated, model=raw_reply.model, attempts_used=attempt)
    if active_hooks.on_exhausted is not None:
        active_hooks.on_exhausted(max_attempts)
    raise LlmInvalidOutput.after_attempts(max_attempts)
