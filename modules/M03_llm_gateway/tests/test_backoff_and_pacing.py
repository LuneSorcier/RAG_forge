import dataclasses
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import BaseModel, SecretStr, ValidationError

from m02_runtime.api import FakeClock, RuntimeContext, open_runtime, write_secret, write_section
from m02_runtime.contracts import Cancelled, RuntimeOpenRequest
from m03_llm_gateway.api import BackoffPolicy, build_gateway
from m03_llm_gateway.contracts import CompletionRequest, LlmSettings, LlmUnavailable
from m03_llm_gateway.selftest.fake_server import LocalOpenAiServer, ScriptedCompletion
from m03_llm_gateway.transport import (
    MAX_RETRY_DELAY_SECONDS,
    MAX_TRANSIENT_RETRIES,
    compute_retry_delay,
    parse_retry_after_header,
)

TEST_SECRET_VALUE = "sk-BACKOFF-SECRET-424242"


class VerdictReply(BaseModel, frozen=True, extra="forbid"):
    topic: str
    relevant: bool


def _prepare_root(tmp_path: Path) -> Path:
    root = tmp_path / "app"
    (root / "config").mkdir(parents=True)
    with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
        write_secret(context, "RAG_FORGE_LLM_API_KEY", SecretStr(TEST_SECRET_VALUE))
    return root


def _configure_llm(
    context: RuntimeContext,
    base_url: str,
    interval: float = 0.0,
) -> None:
    write_section(
        context,
        "llm",
        LlmSettings(
            base_url=base_url,
            model="local-test-model",
            timeout_seconds=5,
            min_request_interval_seconds=interval,
        ),
    )


def _all_log_text(root: Path) -> str:
    return "\n".join(
        path.read_text(encoding="utf-8") for path in (root / "app-runtime-logs").rglob("*.jsonl")
    )


def _read_events(root: Path, event_name: str) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    for log_file in sorted((root / "app-runtime-logs").rglob("*.jsonl")):
        for line in log_file.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            if record.get("event") == event_name:
                payload = record["payload"]
                assert isinstance(payload, dict)
                events.append(payload)
    return events


def test_llm_settings_min_request_interval_defaults_and_validation() -> None:
    defaults = LlmSettings()
    assert defaults.min_request_interval_seconds == 0.0
    assert LlmSettings(min_request_interval_seconds=0).min_request_interval_seconds == 0.0
    assert LlmSettings(min_request_interval_seconds=1.25).min_request_interval_seconds == 1.25

    for invalid in (-0.1, True, False, float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValidationError):
            LlmSettings.model_validate({"min_request_interval_seconds": invalid})


def test_parse_retry_after_numeric_http_date_and_caps() -> None:
    anchor = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    assert parse_retry_after_header("12", anchor) == 12.0
    assert parse_retry_after_header("1.5", anchor) == 1.5
    assert parse_retry_after_header("0", anchor) == 0.0
    assert parse_retry_after_header("-5", anchor) == 0.0
    assert parse_retry_after_header("180", anchor) == MAX_RETRY_DELAY_SECONDS
    assert parse_retry_after_header("Thu, 01 Jan 2026 00:00:15 GMT", anchor) == 15.0
    assert parse_retry_after_header("Thu, 01 Jan 2026 00:05:00 GMT", anchor) == 60.0
    assert parse_retry_after_header("Wed, 31 Dec 2025 23:59:50 GMT", anchor) == 0.0
    assert parse_retry_after_header(None, anchor) is None
    assert parse_retry_after_header("   ", anchor) is None
    assert parse_retry_after_header("not-a-date", anchor) is None
    assert parse_retry_after_header("nan", anchor) is None
    assert parse_retry_after_header("inf", anchor) is None


def test_compute_retry_delay_exponential_jitter_and_cap() -> None:
    anchor = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    assert MAX_TRANSIENT_RETRIES == 5
    zero_jitter = BackoffPolicy(random_unit=lambda: 0.0)
    delays = [compute_retry_delay(attempt, None, zero_jitter, anchor) for attempt in range(1, 7)]
    assert [item.seconds for item in delays] == [2.0, 4.0, 8.0, 16.0, 32.0, 60.0]
    assert all(item.source == "exponential_backoff" for item in delays)

    high_jitter = BackoffPolicy(random_unit=lambda: 1.0)
    jittered = [compute_retry_delay(attempt, None, high_jitter, anchor) for attempt in range(1, 7)]
    assert jittered[0].seconds > 2.0
    assert jittered[1].seconds > 4.0
    assert jittered[4].seconds > 32.0
    assert all(item.seconds <= 60.0 for item in jittered)

    header_delay = compute_retry_delay(1, "9.5", zero_jitter, anchor)
    assert header_delay.seconds == 9.5
    assert header_delay.source == "retry_after"
    huge_delay = compute_retry_delay(2000, None, zero_jitter, anchor)
    assert huge_delay.seconds == MAX_RETRY_DELAY_SECONDS
    assert huge_delay.source == "exponential_backoff"


def test_gateway_honors_numeric_and_http_date_retry_after_headers(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    clock = FakeClock(datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC))
    replies = (
        ScriptedCompletion(status_code=429, extra_headers=(("Retry-After", "12"),)),
        ScriptedCompletion(
            status_code=503,
            extra_headers=(("Retry-After", "Thu, 01 Jan 2026 00:00:20 GMT"),),
        ),
        ScriptedCompletion(status_code=429, extra_headers=(("Retry-After", "180"),)),
        ScriptedCompletion(content='{"topic": "sociocracy", "relevant": true}'),
    )
    with (
        LocalOpenAiServer(replies) as server,
        open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as raw_ctx,
    ):
        context = dataclasses.replace(raw_ctx, clock=clock)
        _configure_llm(context, server.base_url)
        gateway = build_gateway(context, backoff_policy=BackoffPolicy(random_unit=lambda: 0.0))
        result = gateway.complete(
            CompletionRequest(system_prompt="Sys.", user_prompt="Usr."),
            VerdictReply,
        )
    assert result.value == VerdictReply(topic="sociocracy", relevant=True)
    assert len(server.recorded_requests) == 4
    assert clock.monotonic() == pytest.approx(12.0 + 8.0 + 60.0)
    retries = _read_events(root, "llm_transient_retry")
    assert [item["backoff_seconds"] for item in retries] == [12.0, 8.0, 60.0]
    assert [item["delay_source"] for item in retries] == ["retry_after"] * 3
    assert [item["retry_after_honored"] for item in retries] == [True, True, True]


def test_gateway_retries_five_times_with_exponential_backoff_then_succeeds(
    tmp_path: Path,
) -> None:
    root = _prepare_root(tmp_path)
    sleeps: list[float] = []
    replies = (
        ScriptedCompletion(status_code=429),
        ScriptedCompletion(status_code=503),
        ScriptedCompletion(status_code=429),
        ScriptedCompletion(status_code=503),
        ScriptedCompletion(status_code=429),
        ScriptedCompletion(content='{"topic": "fifth-retry", "relevant": true}'),
    )
    policy = BackoffPolicy(sleep_fn=sleeps.append, random_unit=lambda: 0.0)
    with (
        LocalOpenAiServer(replies) as server,
        open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context,
    ):
        _configure_llm(context, server.base_url)
        result = build_gateway(context, backoff_policy=policy).complete(
            CompletionRequest(system_prompt="Sys.", user_prompt="Usr."),
            VerdictReply,
        )
    assert result.value == VerdictReply(topic="fifth-retry", relevant=True)
    assert len(server.recorded_requests) == 6
    assert sleeps == [2.0, 4.0, 8.0, 16.0, 32.0]
    retries = _read_events(root, "llm_transient_retry")
    assert len(retries) == 5
    assert [item["retry_attempt"] for item in retries] == [1, 2, 3, 4, 5]
    assert all(item["max_retries"] == 5 for item in retries)


def test_gateway_exhausts_after_five_transient_retries(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    clock = FakeClock()
    replies = tuple(ScriptedCompletion(status_code=429) for _ in range(7))
    with (
        LocalOpenAiServer(replies) as server,
        open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as raw_ctx,
    ):
        context = dataclasses.replace(raw_ctx, clock=clock)
        _configure_llm(context, server.base_url)
        gateway = build_gateway(context, backoff_policy=BackoffPolicy(random_unit=lambda: 0.0))
        with pytest.raises(LlmUnavailable):
            gateway.complete(
                CompletionRequest(system_prompt="Sys.", user_prompt="Usr."),
                VerdictReply,
            )
    assert len(server.recorded_requests) == 6
    assert clock.monotonic() == pytest.approx(62.0)
    assert len(_read_events(root, "llm_transient_retry")) == 5
    assert len(_read_events(root, "llm_unavailable")) == 1


def test_gateway_enforces_min_request_interval_and_logs_pacing_waits(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    clock = FakeClock()
    replies = tuple(
        ScriptedCompletion(content=f'{{"topic": "call-{idx}", "relevant": true}}')
        for idx in range(4)
    )
    req = CompletionRequest(system_prompt="Sys.", user_prompt="Usr.")
    with (
        LocalOpenAiServer(replies) as server,
        open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as raw_ctx,
    ):
        context = dataclasses.replace(raw_ctx, clock=clock)
        _configure_llm(context, server.base_url, interval=3.0)
        gateway = build_gateway(context)
        gateway.complete(req, VerdictReply)
        assert clock.monotonic() == 0.0
        gateway.complete(req, VerdictReply)
        assert clock.monotonic() == pytest.approx(3.0)
        clock.sleep(1.0)
        gateway.complete(req, VerdictReply)
        assert clock.monotonic() == pytest.approx(6.0)
        clock.sleep(5.0)
        gateway.complete(req, VerdictReply)
        assert clock.monotonic() == pytest.approx(11.0)
    pacing_events = _read_events(root, "llm_request_pacing_wait")
    assert [item["wait_seconds"] for item in pacing_events] == [3.0, 2.0]
    assert all(item["min_request_interval_seconds"] == 3.0 for item in pacing_events)
    assert TEST_SECRET_VALUE not in _all_log_text(root)


def test_gateway_falls_back_on_invalid_retry_after_and_redacts_secrets(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    clock = FakeClock()
    replies = (
        ScriptedCompletion(
            status_code=429,
            echo_auth_in_error=True,
            extra_headers=(("Retry-After", "not-a-valid-header"),),
        ),
        ScriptedCompletion(content='{"topic": "recovered", "relevant": true}'),
    )
    with (
        LocalOpenAiServer(replies) as server,
        open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as raw_ctx,
    ):
        context = dataclasses.replace(raw_ctx, clock=clock)
        _configure_llm(context, server.base_url)
        gateway = build_gateway(context, backoff_policy=BackoffPolicy(random_unit=lambda: 0.0))
        result = gateway.complete(
            CompletionRequest(system_prompt="Sys.", user_prompt="Usr."), VerdictReply
        )
    assert result.value == VerdictReply(topic="recovered", relevant=True)
    retries = _read_events(root, "llm_transient_retry")
    assert len(retries) == 1
    assert retries[0]["backoff_seconds"] == 2.0
    assert retries[0]["delay_source"] == "exponential_backoff"
    assert retries[0]["retry_after_honored"] is False
    assert TEST_SECRET_VALUE not in _all_log_text(root)


def test_gateway_cancels_during_transient_retry_wait(tmp_path: Path) -> None:
    root = _prepare_root(tmp_path)
    replies = (
        ScriptedCompletion(status_code=429, extra_headers=(("Retry-After", "10"),)),
        ScriptedCompletion(content='{"topic": "never", "relevant": true}'),
    )
    with (
        LocalOpenAiServer(replies) as server,
        open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context,
    ):
        _configure_llm(context, server.base_url)

        def cancel_on_sleep(seconds: float) -> None:
            _ = seconds
            context.cancel.cancel()

        gateway = build_gateway(context, backoff_policy=BackoffPolicy(sleep_fn=cancel_on_sleep))
        with pytest.raises(Cancelled):
            gateway.complete(
                CompletionRequest(system_prompt="Sys.", user_prompt="Usr."),
                VerdictReply,
            )
    assert len(server.recorded_requests) == 1
