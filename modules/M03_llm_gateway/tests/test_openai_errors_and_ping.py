import time
from pathlib import Path

import pytest
from pydantic import BaseModel, SecretStr

from m02_runtime.api import open_runtime, write_secret, write_section
from m02_runtime.contracts import Cancelled, RuntimeOpenRequest
from m03_llm_gateway.api import build_gateway
from m03_llm_gateway.contracts import CompletionRequest, LlmSettings, LlmUnavailable
from m03_llm_gateway.selftest.fake_server import (
    LocalOpenAiServer,
    ScriptedCompletion,
    ScriptedModelsResponse,
    allocate_closed_port,
)

TEST_SECRET_VALUE = "sk-UNIT-SECRET-987654"


class PingVerdict(BaseModel, frozen=True, extra="forbid"):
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


def test_openai_gateway_unreachable_service_fails_within_five_seconds(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    closed_port = allocate_closed_port()
    started = time.monotonic()
    with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
        write_section(
            context,
            "llm",
            LlmSettings(
                base_url=f"http://127.0.0.1:{closed_port}/v1",
                model="local-test-model",
                timeout_seconds=120,
            ),
        )
        gateway = build_gateway(context)
        with pytest.raises(LlmUnavailable) as failure:
            gateway.complete(
                CompletionRequest(system_prompt="Sys.", user_prompt="Usr."),
                PingVerdict,
            )
    elapsed = time.monotonic() - started
    assert str(failure.value) == "AI service not reachable"
    assert elapsed < 5.0


def test_openai_gateway_times_out_hanging_server(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    slow = (ScriptedCompletion(content='{"topic": "slow", "relevant": true}', delay_seconds=4.0),)
    with LocalOpenAiServer(slow) as server:
        started = time.monotonic()
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            write_section(
                context,
                "llm",
                LlmSettings(base_url=server.base_url, model="local-test-model", timeout_seconds=1),
            )
            gateway = build_gateway(context)
            with pytest.raises(LlmUnavailable) as failure:
                gateway.complete(
                    CompletionRequest(system_prompt="Sys.", user_prompt="Usr."),
                    PingVerdict,
                )
        elapsed = time.monotonic() - started
    assert str(failure.value) == "AI service not reachable"
    assert elapsed < 5.0


def test_openai_gateway_never_leaks_api_key_in_errors_or_logs(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path, secret_value=TEST_SECRET_VALUE)
    auth_error = (ScriptedCompletion(status_code=401, echo_auth_in_error=True),)
    models_error = ScriptedModelsResponse(status_code=401, echo_auth_in_error=True)
    with LocalOpenAiServer(auth_error, models_response=models_error) as server:
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            write_section(
                context,
                "llm",
                LlmSettings(base_url=server.base_url, model="local-test-model", timeout_seconds=5),
            )
            gateway = build_gateway(context)
            assert gateway.ping() is False
            with pytest.raises(LlmUnavailable) as failure:
                gateway.complete(
                    CompletionRequest(system_prompt="Sys.", user_prompt="Usr."),
                    PingVerdict,
                )
        assert TEST_SECRET_VALUE not in str(failure.value)
        assert TEST_SECRET_VALUE not in repr(failure.value)
        assert failure.value.__cause__ is None
        log_files = list((root / "app-runtime-logs").rglob("*.jsonl"))
        assert log_files
        combined_logs = "\n".join(item.read_text(encoding="utf-8") for item in log_files)
        assert '"M03"' in combined_logs
        assert TEST_SECRET_VALUE not in combined_logs


def test_openai_gateway_ping_reports_true_on_2xx_and_caps_timeout_at_five_seconds(
    tmp_path: Path,
) -> None:
    root = _prepare_root(tmp_path)
    with (
        LocalOpenAiServer() as ok_server,
        open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context,
    ):
        write_section(
            context,
            "llm",
            LlmSettings(base_url=ok_server.base_url, model="local-test-model"),
        )
        assert build_gateway(context).ping() is True

    slow_models = ScriptedModelsResponse(delay_seconds=7.0)
    with LocalOpenAiServer(models_response=slow_models) as slow_server:
        started = time.monotonic()
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            write_section(
                context,
                "llm",
                LlmSettings(
                    base_url=slow_server.base_url,
                    model="local-test-model",
                    timeout_seconds=120,
                ),
            )
            assert build_gateway(context).ping() is False
        assert time.monotonic() - started < 5.0


def test_openai_gateway_respects_cancel_token(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    scripted = (ScriptedCompletion(content='{"topic": "a", "relevant": true}'),)
    with LocalOpenAiServer(scripted) as srv:
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            write_section(
                context,
                "llm",
                LlmSettings(base_url=srv.base_url, model="local-test-model", timeout_seconds=5),
            )
            gateway = build_gateway(context)
            context.cancel.cancel()
            with pytest.raises(Cancelled):
                gateway.complete(
                    CompletionRequest(system_prompt="Sys.", user_prompt="Usr."),
                    PingVerdict,
                )
        assert srv.recorded_requests == ()
