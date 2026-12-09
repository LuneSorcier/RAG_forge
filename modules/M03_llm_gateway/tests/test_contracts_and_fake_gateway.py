import pytest
from pydantic import BaseModel, ValidationError

from m03_llm_gateway.api import FakeLlmGateway
from m03_llm_gateway.contracts import (
    CompletionRequest,
    CompletionResult,
    LlmGateway,
    LlmInvalidOutput,
    LlmSettings,
    LlmUnavailable,
)


class SampleAnswer(BaseModel, frozen=True, extra="forbid"):
    topic: str
    score: float


def test_llm_settings_match_spec_defaults_and_reject_invalid_values() -> None:
    defaults = LlmSettings()
    assert defaults.base_url == "http://127.0.0.1:11434/v1"
    assert defaults.model == "qwen2.5:14b"
    assert defaults.api_key_secret == "RAG_FORGE_LLM_API_KEY"
    assert defaults.timeout_seconds == 120
    assert defaults.max_attempts == 3
    with pytest.raises(ValidationError):
        LlmSettings(max_attempts=0)
    with pytest.raises(ValidationError):
        LlmSettings(timeout_seconds=0)


def test_fake_gateway_returns_typed_result_in_one_attempt() -> None:
    gateway: LlmGateway = FakeLlmGateway(('{"topic": "retrieval", "score": 0.9}',))
    request = CompletionRequest(system_prompt="Be concise.", user_prompt="Rate topic.")
    result: CompletionResult[SampleAnswer] = gateway.complete(request, SampleAnswer)
    assert result.value == SampleAnswer(topic="retrieval", score=0.9)
    assert result.attempts_used == 1
    assert result.model == "fake-llm"
    assert gateway.ping() is True


def test_fake_gateway_strips_surrounding_code_fence_and_keeps_inner_backticks() -> None:
    fenced = '```json\n{"topic": "```py\\nprint(1)\\n```", "score": 0.75}\n```'
    gateway = FakeLlmGateway((fenced,))
    request = CompletionRequest(system_prompt="Return JSON.", user_prompt="Explain.")
    result = gateway.complete(request, SampleAnswer)
    assert result.value == SampleAnswer(topic="```py\nprint(1)\n```", score=0.75)
    assert result.attempts_used == 1


def test_fake_gateway_retries_invalid_output_and_succeeds_on_attempt_two() -> None:
    gateway = FakeLlmGateway(("not json", '```JSON\n{"topic": "rag", "score": 0.8}\n```'))
    request = CompletionRequest(system_prompt="Analyze.", user_prompt="Question.")
    result = gateway.complete(request, SampleAnswer)
    assert result.value == SampleAnswer(topic="rag", score=0.8)
    assert result.attempts_used == 2


def test_fake_gateway_stops_after_max_attempts_with_invalid_output_error() -> None:
    gateway = FakeLlmGateway(("bad", '{"topic": "missing-score"}', '{"score": "nan"}'))
    request = CompletionRequest(system_prompt="Analyze.", user_prompt="Question.")
    with pytest.raises(LlmInvalidOutput) as failure:
        gateway.complete(request, SampleAnswer)
    assert failure.value.attempts_used == 3
    assert str(failure.value) == "AI service returned invalid output after 3 attempts"
    assert failure.value.message == "AI service returned invalid output after 3 attempts"


def test_fake_gateway_appends_response_schema_to_system_prompt() -> None:
    gateway = FakeLlmGateway(('{"topic": "schema", "score": 1.0}',))
    request = CompletionRequest(system_prompt="Custom instruction.", user_prompt="Prompt.")
    gateway.complete(request, SampleAnswer)
    assert len(gateway.recorded_prompts) == 1
    sent_system, sent_user = gateway.recorded_prompts[0]
    assert sent_system.startswith("Custom instruction.")
    assert '"topic"' in sent_system
    assert '"score"' in sent_system
    assert sent_user == "Prompt."


def test_fake_gateway_reports_unavailable_when_unreachable_or_empty() -> None:
    unreachable = FakeLlmGateway(('{"topic": "x", "score": 1.0}',), reachable=False)
    request = CompletionRequest(system_prompt="Sys.", user_prompt="Usr.")
    assert unreachable.ping() is False
    with pytest.raises(LlmUnavailable) as failure:
        unreachable.complete(request, SampleAnswer)
    assert str(failure.value) == "AI service not reachable"
    assert failure.value.message == "AI service not reachable"

    exhausted = FakeLlmGateway(())
    with pytest.raises(LlmUnavailable, match="AI service not reachable"):
        exhausted.complete(request, SampleAnswer)


class SecondaryAnswer(BaseModel, frozen=True, extra="forbid"):
    label: str


def test_settings_and_request_reject_blank_url_bad_scheme_and_nan_temperature() -> None:
    with pytest.raises(ValidationError):
        LlmSettings(base_url="   ")
    with pytest.raises(ValidationError):
        LlmSettings(base_url="ftp://127.0.0.1/v1")
    with pytest.raises(ValidationError):
        LlmSettings(model="  ")
    with pytest.raises(ValidationError):
        CompletionRequest(system_prompt="Sys", user_prompt="Usr", temperature=float("nan"))


def test_fake_gateway_handles_tilde_fences_multilingual_text_and_sequential_models() -> None:
    answers = (
        '~~~json\n{"topic": "ハイブリッド検索 / Поиск / بحث", "score": 0.99}\n~~~',
        '{"label": "second-call"}',
    )
    gateway = FakeLlmGateway(answers)
    first = gateway.complete(
        CompletionRequest(system_prompt="First", user_prompt="Query 1"),
        SampleAnswer,
    )
    second = gateway.complete(
        CompletionRequest(system_prompt="Second", user_prompt="Query 2"),
        SecondaryAnswer,
    )
    assert first.value == SampleAnswer(topic="ハイブリッド検索 / Поиск / بحث", score=0.99)
    assert second.value == SecondaryAnswer(label="second-call")
