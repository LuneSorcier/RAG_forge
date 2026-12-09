import json
from pathlib import Path

import pytest
from pydantic import BaseModel, SecretStr

from m02_runtime.api import open_runtime, write_secret, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.api import OpenAiCompatibleGateway, build_gateway
from m03_llm_gateway.contracts import (
    CompletionRequest,
    LlmInvalidOutput,
    LlmSettings,
)
from m03_llm_gateway.selftest.fake_server import LocalOpenAiServer, ScriptedCompletion

TEST_SECRET_VALUE = "sk-UNIT-SECRET-987654"


class TopicVerdict(BaseModel, frozen=True, extra="forbid"):
    topic: str
    relevant: bool


def _prepare_root(tmp_path: Path, secret_value: str | None = TEST_SECRET_VALUE) -> Path:
    root = tmp_path / "app"
    (root / "config").mkdir(parents=True)
    request = RuntimeOpenRequest(repo_root=root, process_kind="selftest")
    with open_runtime(request) as context:
        if secret_value is not None:
            write_secret(context, "RAG_FORGE_LLM_API_KEY", SecretStr(secret_value))
    return root


def test_openai_gateway_valid_answer_in_one_attempt_and_schema_appended(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    reply = '{"topic": "hybrid search", "relevant": true}'
    with LocalOpenAiServer((ScriptedCompletion(content=reply),)) as server:
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            write_section(
                context,
                "llm",
                LlmSettings(base_url=server.base_url, model="local-test-model", timeout_seconds=5),
            )
            gateway = build_gateway(context)
            assert isinstance(gateway, OpenAiCompatibleGateway)
            result = gateway.complete(
                CompletionRequest(system_prompt="Classify topic.", user_prompt="Hybrid RAG"),
                TopicVerdict,
            )
            gateway.close()
        assert result.value == TopicVerdict(topic="hybrid search", relevant=True)
        assert result.attempts_used == 1
        assert result.model == "local-test-model"
        assert len(server.recorded_requests) == 1
        sent = server.recorded_requests[0]
        assert sent.authorization == f"Bearer {TEST_SECRET_VALUE}"
        payload = json.loads(sent.body_text)
        system_content = payload["messages"][0]["content"]
        assert system_content.startswith("Classify topic.")
        assert '"relevant"' in system_content
        assert '"topic"' in system_content


def test_openai_gateway_retries_invalid_reply_and_strips_code_fence(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    replies = (
        ScriptedCompletion(content="not json"),
        ScriptedCompletion(content='```json\n{"topic": "ocr", "relevant": true}\n```'),
    )
    with LocalOpenAiServer(replies) as server:
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            write_section(
                context,
                "llm",
                LlmSettings(base_url=server.base_url, model="local-test-model", timeout_seconds=5),
            )
            gateway = build_gateway(context)
            result = gateway.complete(
                CompletionRequest(system_prompt="Return JSON.", user_prompt="OCR"),
                TopicVerdict,
            )
        assert result.value == TopicVerdict(topic="ocr", relevant=True)
        assert result.attempts_used == 2
        assert len(server.recorded_requests) == 2


def test_openai_gateway_stops_after_three_invalid_answers(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    replies = (
        ScriptedCompletion(content="bad-1"),
        ScriptedCompletion(content='{"topic": "missing-relevant"}'),
        ScriptedCompletion(empty_choices=True),
    )
    with LocalOpenAiServer(replies) as server:
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            write_section(
                context,
                "llm",
                LlmSettings(base_url=server.base_url, model="local-test-model", timeout_seconds=5),
            )
            gateway = build_gateway(context)
            with pytest.raises(LlmInvalidOutput) as failure:
                gateway.complete(
                    CompletionRequest(system_prompt="Return JSON.", user_prompt="Test"),
                    TopicVerdict,
                )
        assert failure.value.attempts_used == 3
        assert str(failure.value) == "AI service returned invalid output after 3 attempts"


def test_openai_gateway_allows_missing_api_key_without_using_env_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-ENV-SHOULD-NOT-BE-USED-999")
    root = _prepare_root(tmp_path, secret_value=None)
    reply = '{"topic": "ollama", "relevant": true}'
    with LocalOpenAiServer((ScriptedCompletion(content=reply),)) as server:
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            write_section(
                context,
                "llm",
                LlmSettings(base_url=server.base_url, model="local-test-model", timeout_seconds=5),
            )
            gateway = build_gateway(context)
            result = gateway.complete(
                CompletionRequest(system_prompt="Classify.", user_prompt="Ollama"),
                TopicVerdict,
            )
        assert result.value == TopicVerdict(topic="ollama", relevant=True)
        assert server.recorded_requests[0].authorization != "Bearer sk-ENV-SHOULD-NOT-BE-USED-999"


def test_openai_gateway_direct_empty_secret_and_sanitized_url_logging(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path, secret_value=None)
    reply = '{"topic": "direct", "relevant": true}'
    with (
        LocalOpenAiServer((ScriptedCompletion(content=reply),)) as server,
        open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context,
    ):
        settings = LlmSettings(base_url=server.base_url, model="local-test-model")
        gateway = OpenAiCompatibleGateway(settings, SecretStr("  "), context.logger)
        try:
            result = gateway.complete(
                CompletionRequest(system_prompt="Sys.", user_prompt="Direct"),
                TopicVerdict,
            )
            assert result.value == TopicVerdict(topic="direct", relevant=True)
        finally:
            gateway.close()

        url_with_query = f"{server.base_url}?token=inline-query-secret"
        query_settings = LlmSettings(base_url=url_with_query, model="local-test-model")
        query_gateway = OpenAiCompatibleGateway(query_settings, None, context.logger)
        try:
            assert "inline-query-secret" not in repr(query_gateway)
            query_gateway.ping()
        finally:
            query_gateway.close()
    log_files = list((root / "app-runtime-logs").rglob("*.jsonl"))
    combined_logs = "\n".join(item.read_text(encoding="utf-8") for item in log_files)
    assert "inline-query-secret" not in combined_logs
