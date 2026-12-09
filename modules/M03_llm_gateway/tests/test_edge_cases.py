from pathlib import Path
from urllib.parse import urlsplit

import pytest
from pydantic import BaseModel, SecretStr, ValidationError

from m02_runtime.api import open_runtime, write_secret, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.api import FakeLlmGateway, OpenAiCompatibleGateway, build_gateway, main
from m03_llm_gateway.contracts import (
    CompletionRequest,
    LlmInvalidOutput,
    LlmSettings,
    LlmUnavailable,
)
from m03_llm_gateway.selftest.fake_server import (
    LocalOpenAiServer,
    ScriptedCompletion,
    ScriptedModelsResponse,
)

EDGE_SECRET_VALUE = "sk-EDGE-SECRET-123456"


class EdgeAnswer(BaseModel, frozen=True, extra="forbid"):
    topic: str
    score: float


def _prepare_edge_root(tmp_path: Path, secret_value: str = EDGE_SECRET_VALUE) -> Path:
    root = tmp_path / "edge-app"
    (root / "config").mkdir(parents=True)
    with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
        write_secret(context, "RAG_FORGE_LLM_API_KEY", SecretStr(secret_value))
    return root


def test_llm_settings_rejects_missing_host_invalid_ports_control_chars_and_bools() -> None:
    bad_urls = (
        "http://",
        "https:///v1",
        "http://127.0.0.1:99999/v1",
        "http://127.0.0.1:0/v1",
        "http://127.0.0.1:abc/v1",
        "http://127.0.0.1:11434/v1\nX: y",
        "http://127.0.0.1:11434/v1 bad",
    )
    for bad_url in bad_urls:
        with pytest.raises(ValidationError):
            LlmSettings(base_url=bad_url)

    with pytest.raises(ValidationError):
        LlmSettings(model="qwen\n2.5")
    with pytest.raises(ValidationError):
        LlmSettings(api_key_secret="KEY\nBAD")
    with pytest.raises(ValidationError):
        LlmSettings(timeout_seconds=True)
    with pytest.raises(ValidationError):
        LlmSettings(max_attempts=True)
    with pytest.raises(ValidationError):
        CompletionRequest(system_prompt="s", user_prompt="u", temperature=True)


def test_llm_settings_accepts_valid_urls_and_empty_secret_name() -> None:
    gemini = LlmSettings(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        api_key_secret="",
    )
    assert gemini.base_url.endswith("/openai/")
    assert gemini.api_key_secret == ""

    ipv6 = LlmSettings(base_url="http://[::1]:11434/v1")
    assert ipv6.base_url == "http://[::1]:11434/v1"

    upper = LlmSettings(base_url="HTTP://127.0.0.1:11434/v1")
    assert upper.base_url == "HTTP://127.0.0.1:11434/v1"


def test_llm_invalid_output_formats_singular_and_plural_attempts() -> None:
    single = LlmInvalidOutput.after_attempts(1)
    assert single.attempts_used == 1
    assert str(single) == "AI service returned invalid output after 1 attempt"

    triple = LlmInvalidOutput.after_attempts(3)
    assert triple.attempts_used == 3
    assert str(triple) == "AI service returned invalid output after 3 attempts"


def test_structured_strips_bom_single_line_and_crlf_fences() -> None:
    request = CompletionRequest(system_prompt="Return JSON.", user_prompt="Go.")
    bom_plain = FakeLlmGateway(('\ufeff{"topic": "bom", "score": 0.5}',))
    assert bom_plain.complete(request, EdgeAnswer).value == EdgeAnswer(topic="bom", score=0.5)

    bom_fenced = FakeLlmGateway(('\ufeff```json\n{"topic": "bom-fence", "score": 0.6}\n```',))
    assert bom_fenced.complete(request, EdgeAnswer).value == EdgeAnswer(
        topic="bom-fence", score=0.6
    )

    one_line = FakeLlmGateway(('```{"topic": "one-line", "score": 0.7}```',))
    assert one_line.complete(request, EdgeAnswer).value == EdgeAnswer(topic="one-line", score=0.7)

    crlf = FakeLlmGateway(('```json\r\n{"topic": "crlf", "score": 0.8}\r\n```',))
    assert crlf.complete(request, EdgeAnswer).value == EdgeAnswer(topic="crlf", score=0.8)


def test_structured_retries_unclosed_mismatched_and_prose_wrapped_fences() -> None:
    request = CompletionRequest(system_prompt="Return JSON.", user_prompt="Go.")
    for bad_reply in (
        '```json\n{"topic": "unclosed", "score": 0.8}',
        '```json\n{"topic": "bad", "score": 0.8}\n~~~',
        'Result:\n```json\n{"topic": "bad", "score": 0.8}\n```',
    ):
        gateway = FakeLlmGateway((bad_reply, '{"topic": "recovered", "score": 0.9}'))
        result = gateway.complete(request, EdgeAnswer)
        assert result.attempts_used == 2
        assert result.value == EdgeAnswer(topic="recovered", score=0.9)


def test_fake_gateway_empty_answers_and_constructor_validation() -> None:
    request = CompletionRequest(system_prompt="Sys.", user_prompt="Usr.")
    empty = FakeLlmGateway(())
    assert empty.ping() is False
    with pytest.raises(LlmUnavailable, match="AI service not reachable"):
        empty.complete(request, EdgeAnswer)

    empty_reachable = FakeLlmGateway((), reachable=True)
    assert empty_reachable.ping() is True
    with pytest.raises(LlmUnavailable, match="AI service not reachable"):
        empty_reachable.complete(request, EdgeAnswer)

    unreachable_with_answers = FakeLlmGateway(('{"topic": "a", "score": 1.0}',), reachable=False)
    assert unreachable_with_answers.ping() is False

    with pytest.raises(ValueError, match="max_attempts"):
        FakeLlmGateway((), max_attempts=True)
    with pytest.raises(ValueError, match="max_attempts"):
        FakeLlmGateway((), max_attempts=0)
    with pytest.raises(ValueError, match="model"):
        FakeLlmGateway((), model="   ")


def test_openai_gateway_handles_non_json_200_and_missing_message_cleanly(tmp_path: Path) -> None:
    root = _prepare_edge_root(tmp_path)
    request = CompletionRequest(system_prompt="Sys.", user_prompt="Usr.")
    replies = (
        ScriptedCompletion(status_code=200, content_type="text/html", raw_body=b"<html>Bad</html>"),
        ScriptedCompletion(status_code=200, content_type="application/json", raw_body=b"not json"),
        ScriptedCompletion(
            status_code=200, content_type="application/json", raw_body=b'{"choices": [{}]}'
        ),
        ScriptedCompletion(content='{"topic": "ok", "score": 0.9}'),
    )
    with (
        LocalOpenAiServer(replies) as server,
        open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context,
    ):
        write_section(
            context,
            "llm",
            LlmSettings(base_url=server.base_url, model="local-test-model", timeout_seconds=5),
        )
        gateway = build_gateway(context)
        assert isinstance(gateway, OpenAiCompatibleGateway)
        with gateway:
            with pytest.raises(LlmUnavailable, match="AI service not reachable"):
                gateway.complete(request, EdgeAnswer)
            with pytest.raises(LlmUnavailable, match="AI service not reachable"):
                gateway.complete(request, EdgeAnswer)
            result = gateway.complete(request, EdgeAnswer)
            assert result.attempts_used == 2
            assert result.value == EdgeAnswer(topic="ok", score=0.9)


def test_openai_gateway_ignores_env_org_project_and_detaches_exception_context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_ORG_ID", "org-secret-env")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-secret-env")
    root = _prepare_edge_root(tmp_path, secret_value=EDGE_SECRET_VALUE)
    replies = (ScriptedCompletion(status_code=401, echo_auth_in_error=True),)
    with LocalOpenAiServer(replies) as server:
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            write_section(
                context,
                "llm",
                LlmSettings(base_url=server.base_url, model="local-test-model", timeout_seconds=5),
            )
            gateway = build_gateway(context)
            assert isinstance(gateway, OpenAiCompatibleGateway)
            with gateway, pytest.raises(LlmUnavailable) as failure:
                gateway.complete(CompletionRequest(system_prompt="S", user_prompt="U"), EdgeAnswer)
            assert failure.value.__cause__ is None
            assert failure.value.__context__ is None
            assert EDGE_SECRET_VALUE not in repr(failure.value)
        assert server.recorded_requests[0].openai_organization is None
        assert server.recorded_requests[0].openai_project is None


def test_openai_gateway_trailing_slash_url_credentials_and_ping_statuses(tmp_path: Path) -> None:
    root = _prepare_edge_root(tmp_path)
    with LocalOpenAiServer(
        (ScriptedCompletion(content='{"topic": "slash", "score": 1.0}'),),
        models_response=ScriptedModelsResponse(status_code=204),
    ) as server:
        parsed = urlsplit(server.base_url)
        cred_url = f"http://user:supersecret@{parsed.hostname}:{parsed.port}/v1/"
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            settings = LlmSettings(base_url=cred_url, model="local-test-model", timeout_seconds=5)
            with OpenAiCompatibleGateway(settings, None, context.logger) as gateway:
                assert "supersecret" not in repr(gateway)
                assert gateway.ping() is True
                result = gateway.complete(
                    CompletionRequest(system_prompt="S", user_prompt="U"),
                    EdgeAnswer,
                )
                assert result.value == EdgeAnswer(topic="slash", score=1.0)
            server.reset_script(models_response=ScriptedModelsResponse(status_code=403))
            with OpenAiCompatibleGateway(settings, None, context.logger) as gateway:
                assert gateway.ping() is False
            server.reset_script(models_response=ScriptedModelsResponse(status_code=500))
            with OpenAiCompatibleGateway(settings, None, context.logger) as gateway:
                assert gateway.ping() is False
    logs = "\n".join(
        p.read_text(encoding="utf-8") for p in (root / "app-runtime-logs").rglob("*.jsonl")
    )
    assert "supersecret" not in logs


def test_ping_handles_missing_root_and_corrupt_secrets_without_traceback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = tmp_path / "does-not-exist"
    monkeypatch.setattr("sys.argv", ["rag-forge-m03", "ping", "--root", str(missing)])
    with pytest.raises(SystemExit) as missing_exit:
        main()
    assert missing_exit.value.code == 1
    assert capsys.readouterr().out.strip() == "DEGRADED"

    corrupt_root = tmp_path / "corrupt"
    (corrupt_root / "config").mkdir(parents=True)
    (corrupt_root / "config" / "secrets.env").write_bytes(b"\xff\xfe")
    monkeypatch.setattr("sys.argv", ["rag-forge-m03", "ping", "--root", str(corrupt_root)])
    with pytest.raises(SystemExit) as corrupt_exit:
        main()
    assert corrupt_exit.value.code == 1
    assert capsys.readouterr().out.strip() == "DEGRADED"
