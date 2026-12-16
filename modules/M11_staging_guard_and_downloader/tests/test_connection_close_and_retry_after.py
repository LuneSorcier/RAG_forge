import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import override

import httpx
import pytest

from m02_runtime.api import FakeClock, RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m11_staging_guard.contracts import DestinationPolicy, DownloadLimits
from m11_staging_guard.downloader import RETRY_BACKOFF_SECONDS, download_with_retries
from m11_staging_guard.stream import DownloadContext, DownloadRequest


class _RecordingClock(FakeClock):
    def __init__(self) -> None:
        super().__init__()
        self.sleeps: list[float] = []

    @override
    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        super().sleep(seconds)


def _patch_transport(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
) -> None:
    real_client = httpx.Client

    def _fake_client(*args: object, **kwargs: object) -> httpx.Client:
        _ = (args, kwargs)
        return real_client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(httpx, "Client", _fake_client)


def _download_ctx(
    ctx: RuntimeContext,
    clock: _RecordingClock,
    timeout_seconds: float = 60.0,
    max_attempts: int = 3,
    max_retry_after_seconds: float | None = None,
) -> DownloadContext:
    timed_runtime = dataclasses.replace(ctx, clock=clock)
    limits = DownloadLimits(
        max_bytes=1024 * 1024,
        timeout_seconds=timeout_seconds,
        max_attempts=max_attempts,
    )
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0")
    if max_retry_after_seconds is None:
        return DownloadContext(
            runtime=timed_runtime,
            limits=limits,
            policy=policy,
            delete_retry_seconds=0.1,
        )
    return DownloadContext(
        runtime=timed_runtime,
        limits=limits,
        policy=policy,
        delete_retry_seconds=0.1,
        max_retry_after_seconds=max_retry_after_seconds,
    )


def test_remote_protocol_error_sends_connection_close_on_retry_attempts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded: list[httpx.Request] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        recorded.append(request)
        if len(recorded) < 3:
            message = "Server disconnected without sending a response."
            raise httpx.RemoteProtocolError(message)
        return httpx.Response(200, content=b"%PDF-1.4\nok\n%%EOF\n")

    _patch_transport(monkeypatch, _handler)
    clock = _RecordingClock()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        req = DownloadRequest(url="https://93.184.216.34/paper.pdf", channel="open_link")
        result = download_with_retries(req, _download_ctx(ctx, clock))
        if result.path is not None:
            result.path.unlink(missing_ok=True)
    assert result.status == "staged"
    assert result.attempts_used == 3
    assert recorded[0].headers.get("connection") != "close"
    assert recorded[1].headers.get("connection") == "close"
    assert recorded[2].headers.get("connection") == "close"


def test_dropped_read_error_sends_connection_close_on_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded: list[httpx.Request] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        recorded.append(request)
        if len(recorded) == 1:
            message = "connection reset by peer"
            raise httpx.ReadError(message)
        return httpx.Response(200, content=b"%PDF-1.4\nok\n%%EOF\n")

    _patch_transport(monkeypatch, _handler)
    clock = _RecordingClock()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        req = DownloadRequest(url="https://93.184.216.34/paper.pdf", channel="open_link")
        result = download_with_retries(req, _download_ctx(ctx, clock))
        if result.path is not None:
            result.path.unlink(missing_ok=True)
    assert result.status == "staged"
    assert result.attempts_used == 2
    assert recorded[0].headers.get("connection") != "close"
    assert recorded[1].headers.get("connection") == "close"


def test_retry_after_numeric_header_honored_on_429_and_503(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = [
        httpx.Response(429, headers={"Retry-After": "2"}),
        httpx.Response(503, headers={"Retry-After": "1.5"}),
        httpx.Response(200, content=b"%PDF-1.4\nok\n%%EOF\n"),
    ]
    recorded: list[httpx.Request] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        recorded.append(request)
        return responses[len(recorded) - 1]

    _patch_transport(monkeypatch, _handler)
    clock = _RecordingClock()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        req = DownloadRequest(url="https://93.184.216.34/paper.pdf", channel="open_link")
        result = download_with_retries(req, _download_ctx(ctx, clock))
        if result.path is not None:
            result.path.unlink(missing_ok=True)
    assert result.status == "staged"
    assert result.attempts_used == 3
    assert clock.sleeps == [2.0, 1.5]
    assert recorded[1].headers.get("connection") != "close"


def test_retry_after_bounded_by_max_cap_and_remaining_deadline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _cap_handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(429, headers={"Retry-After": "120"})

    _patch_transport(monkeypatch, _cap_handler)
    cap_clock = _RecordingClock()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        req = DownloadRequest(url="https://93.184.216.34/paper.pdf", channel="open_link")
        cap_ctx = _download_ctx(
            ctx, cap_clock, timeout_seconds=60.0, max_attempts=2, max_retry_after_seconds=5.0
        )
        cap_result = download_with_retries(req, cap_ctx)
    assert cap_result.status == "failed"
    assert cap_clock.sleeps == [5.0]

    rem_clock = _RecordingClock()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        req = DownloadRequest(url="https://93.184.216.34/paper.pdf", channel="open_link")
        rem_ctx = _download_ctx(
            ctx, rem_clock, timeout_seconds=3.0, max_attempts=2, max_retry_after_seconds=30.0
        )
        rem_result = download_with_retries(req, rem_ctx)
    assert rem_result.status == "timed_out"
    assert rem_clock.sleeps == [3.0]


@pytest.mark.parametrize(
    "raw_header",
    ["not-a-number", "-5", "nan", "inf", "Wed, 21 Oct 2026 07:28:00 GMT"],
)
def test_invalid_retry_after_falls_back_to_fast_backoff(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    raw_header: str,
) -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(429, headers={"Retry-After": raw_header})

    _patch_transport(monkeypatch, _handler)
    clock = _RecordingClock()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        req = DownloadRequest(url="https://93.184.216.34/paper.pdf", channel="open_link")
        download_with_retries(req, _download_ctx(ctx, clock, max_attempts=2))
    assert clock.sleeps == [RETRY_BACKOFF_SECONDS]


def test_zero_retry_after_sleeps_zero_seconds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        _ = request
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, content=b"%PDF-1.4\nok\n%%EOF\n")

    _patch_transport(monkeypatch, _handler)
    clock = _RecordingClock()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        req = DownloadRequest(url="https://93.184.216.34/paper.pdf", channel="open_link")
        result = download_with_retries(req, _download_ctx(ctx, clock, max_attempts=2))
        if result.path is not None:
            result.path.unlink(missing_ok=True)
    assert result.status == "staged"
    assert clock.sleeps == [0.0]
