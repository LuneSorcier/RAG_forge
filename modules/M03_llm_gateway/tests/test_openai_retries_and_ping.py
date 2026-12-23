import dataclasses
import http.client
import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from pydantic import BaseModel, SecretStr

from m02_runtime.api import FakeClock, open_runtime, write_secret, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.api import build_gateway
from m03_llm_gateway.contracts import CompletionRequest, LlmSettings, LlmUnavailable
from m03_llm_gateway.selftest.fake_server import LocalOpenAiServer, ScriptedCompletion

TEST_SECRET_VALUE = "sk-UNIT-SECRET-987654"


class TopicCheck(BaseModel, frozen=True, extra="forbid"):
    topic: str
    relevant: bool


def _prepare_root(tmp_path: Path) -> Path:
    root = tmp_path / "app"
    (root / "config").mkdir(parents=True)
    with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
        write_secret(context, "RAG_FORGE_LLM_API_KEY", SecretStr(TEST_SECRET_VALUE))
    return root


def _payload_dict(record: dict[str, object]) -> dict[str, object]:
    payload = record["payload"]
    assert isinstance(payload, dict)
    return payload


def _read_log_records(root: Path) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for log_file in sorted((root / "app-runtime-logs").rglob("*.jsonl")):
        records.extend(
            json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()
        )
    return records


def test_ping_fails_on_404_model_even_when_models_endpoint_returns_200(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    with LocalOpenAiServer() as server:
        parsed = urlsplit(server.base_url)
        conn = http.client.HTTPConnection(parsed.hostname or "127.0.0.1", parsed.port or 80)
        conn.request("GET", f"{parsed.path}/models")
        models_status = conn.getresponse().status
        conn.close()
        assert models_status == 200
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            write_section(
                context,
                "llm",
                LlmSettings(base_url=server.base_url, model="missing-model", timeout_seconds=5),
            )
            assert build_gateway(context).ping() is False
        ping_posts = [
            req for req in server.recorded_requests if req.path.endswith("/chat/completions")
        ]
        assert len(ping_posts) == 1
        assert json.loads(ping_posts[0].body_text)["max_tokens"] == 1
    records = _read_log_records(root)
    failed_events = [rec for rec in records if rec.get("event") == "llm_ping_failed"]
    assert failed_events
    ping_payload = failed_events[-1]["payload"]
    assert isinstance(ping_payload, dict)
    assert ping_payload == {
        "base_url": server.base_url,
        "model": "missing-model",
        "error_kind": "NotFoundError",
        "status_code": 404,
        "error_detail": ping_payload["error_detail"],
    }


def test_api_status_error_logs_redacted_error_detail_capped_at_200_chars(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    long_msg = f"Model missing for key {TEST_SECRET_VALUE} " + ("x" * 260)
    replies = (
        ScriptedCompletion(status_code=404, echo_auth_in_error=True, error_message=long_msg),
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
        with pytest.raises(LlmUnavailable):
            build_gateway(context).complete(
                CompletionRequest(system_prompt="Sys.", user_prompt="Usr."),
                TopicCheck,
            )
    records = _read_log_records(root)
    unavailable = [rec for rec in records if rec.get("event") == "llm_unavailable"]
    assert len(unavailable) == 1
    payload = unavailable[0]["payload"]
    assert isinstance(payload, dict)
    assert payload["status_code"] == 404
    detail = payload["error_detail"]
    assert isinstance(detail, str)
    assert 0 < len(detail) <= 200
    assert "***" in detail
    combined = "\n".join(
        p.read_text(encoding="utf-8") for p in (root / "app-runtime-logs").rglob("*.jsonl")
    )
    assert TEST_SECRET_VALUE not in combined


def test_transient_429_and_503_retry_and_succeed(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    clock = FakeClock()
    replies = (
        ScriptedCompletion(status_code=429),
        ScriptedCompletion(status_code=503),
        ScriptedCompletion(content='{"topic": "recovered", "relevant": true}'),
    )
    with (
        LocalOpenAiServer(replies) as server,
        open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as raw_ctx,
    ):
        context = dataclasses.replace(raw_ctx, clock=clock)
        write_section(
            context,
            "llm",
            LlmSettings(base_url=server.base_url, model="local-test-model", timeout_seconds=5),
        )
        result = build_gateway(context).complete(
            CompletionRequest(system_prompt="Sys.", user_prompt="Usr."),
            TopicCheck,
        )
    assert result.value == TopicCheck(topic="recovered", relevant=True)
    assert len(server.recorded_requests) == 3
    retries = [rec for rec in _read_log_records(root) if rec.get("event") == "llm_transient_retry"]
    assert len(retries) == 2
    assert [_payload_dict(rec)["status_code"] for rec in retries] == [429, 503]


def test_transient_429_exhausts_after_five_retries(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    clock = FakeClock()
    replies = tuple(ScriptedCompletion(status_code=429) for _ in range(7))
    with (
        LocalOpenAiServer(replies) as server,
        open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as raw_ctx,
    ):
        context = dataclasses.replace(raw_ctx, clock=clock)
        write_section(
            context,
            "llm",
            LlmSettings(base_url=server.base_url, model="local-test-model", timeout_seconds=5),
        )
        with pytest.raises(LlmUnavailable):
            build_gateway(context).complete(
                CompletionRequest(system_prompt="Sys.", user_prompt="Usr."),
                TopicCheck,
            )
    assert len(server.recorded_requests) == 6
    unavailable = [rec for rec in _read_log_records(root) if rec.get("event") == "llm_unavailable"]
    assert len(unavailable) == 1
    assert _payload_dict(unavailable[0])["status_code"] == 429


@pytest.mark.parametrize("status_code", [400, 401, 403, 404])
def test_permanent_4xx_errors_fail_fast_without_retry(tmp_path: Path, status_code: int) -> None:
    root = _prepare_root(tmp_path)
    replies = (
        ScriptedCompletion(status_code=status_code),
        ScriptedCompletion(content='{"topic": "unused", "relevant": true}'),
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
        with pytest.raises(LlmUnavailable):
            build_gateway(context).complete(
                CompletionRequest(system_prompt="Sys.", user_prompt="Usr."),
                TopicCheck,
            )
    assert len(server.recorded_requests) == 1
