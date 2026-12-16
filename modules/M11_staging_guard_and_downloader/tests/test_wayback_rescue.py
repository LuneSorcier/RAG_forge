import json
import socket
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.api import open_staging_guard
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    DestinationPolicy,
    DownloadLimits,
    NoExtendedAccess,
    StagingSettings,
    TargetLink,
)
from m11_staging_guard.stream import DownloadAttemptResult, DownloadContext
from m11_staging_guard.wayback import is_wayback_rescuable, lookup_wayback_snapshot


def _patch_mock_transport(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
) -> None:
    real_client = httpx.Client

    def _fake_client(*args: object, **kwargs: object) -> httpx.Client:
        _ = (args, kwargs)
        return real_client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(httpx, "Client", _fake_client)


def _wayback_handler(
    snapshot_url: str,
    requested_urls: list[str],
) -> Callable[[httpx.Request], httpx.Response]:
    def _handle(request: httpx.Request) -> httpx.Response:
        url_text = str(request.url)
        requested_urls.append(url_text)
        if url_text.startswith("https://archive.org/wayback/available"):
            body = json.dumps(
                {
                    "archived_snapshots": {
                        "closest": {"available": True, "url": snapshot_url, "status": "200"}
                    }
                }
            )
            return httpx.Response(200, text=body, headers={"content-type": "application/json"})
        if url_text == snapshot_url:
            return httpx.Response(
                200,
                content=b"%PDF-1.4 rescued",
                headers={"content-type": "application/pdf"},
            )
        return httpx.Response(404)

    return _handle


def test_staging_settings_wayback_rescue_defaults_false_and_rescuable_predicate() -> None:
    assert StagingSettings().wayback_rescue_enabled is False
    assert StagingSettings(wayback_rescue_enabled=True).wayback_rescue_enabled is True
    assert is_wayback_rescuable(DownloadAttemptResult(status="failed", failure_reason="HTTP 404"))
    assert is_wayback_rescuable(DownloadAttemptResult(status="failed", failure_reason="HTTP 410"))
    assert is_wayback_rescuable(
        DownloadAttemptResult(status="failed", failure_reason="Could not resolve host dead.example")
    )
    assert not is_wayback_rescuable(
        DownloadAttemptResult(status="failed", failure_reason="HTTP 403")
    )
    assert not is_wayback_rescuable(
        DownloadAttemptResult(status="exceeded_byte_limit", failure_reason="too big")
    )


def test_wayback_disabled_by_default_never_queries_archive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested_urls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(404)

    _patch_mock_transport(monkeypatch, _handler)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        write_section(ctx, "staging", StagingSettings(delete_retry_seconds=0.1))
        limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=1)
        policy = DestinationPolicy(user_agent="RAG-Forge/1.0")
        target = AcquisitionTarget(
            canonical_id=CanonicalSourceId("url:dead-default"),
            source_kind="web_page",
            title="Dead Default",
            links=(TargetLink(url="https://93.184.216.34/missing.pdf", channel="open_link"),),
            allow_extended=False,
        )
        with (
            open_staging_guard(ctx, limits, policy, NoExtendedAccess()) as guard,
            guard.acquire(target) as outcome,
        ):
            assert outcome.status == "failed"
    assert requested_urls == ["https://93.184.216.34/missing.pdf"]


def _open_target(canonical_id: str, url: str) -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId(canonical_id),
        source_kind="academic_paper",
        title=canonical_id,
        links=(TargetLink(url=url, channel="open_link"),),
        allow_extended=False,
    )


def test_wayback_rescue_stages_valid_snapshot_on_404_and_dns_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot_url = "https://93.184.216.34/web/20240101/paper.pdf"
    requested_urls: list[str] = []

    def _fake_resolve(host: str, port: int) -> tuple[str, ...]:
        _ = port
        if host == "nxdomain.example":
            raise socket.gaierror("nxdomain")
        return ("93.184.216.34",)

    monkeypatch.setattr("m11_staging_guard.destination.resolve_host_addresses", _fake_resolve)
    _patch_mock_transport(monkeypatch, _wayback_handler(snapshot_url, requested_urls))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        write_section(
            ctx, "staging", StagingSettings(delete_retry_seconds=0.1, wayback_rescue_enabled=True)
        )
        limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=1)
        policy = DestinationPolicy(user_agent="RAG-Forge/1.0")
        with open_staging_guard(ctx, limits, policy, NoExtendedAccess()) as guard:
            with guard.acquire(_open_target("url:dead-404", "https://dead.example/p.pdf")) as o404:
                assert o404.status == "staged"
                assert o404.artifact is not None
                assert o404.artifact.resolved_url == snapshot_url
                assert o404.artifact.path.read_bytes() == b"%PDF-1.4 rescued"
            with guard.acquire(_open_target("url:dead-dns", "https://nxdomain.example/p")) as odns:
                assert odns.status == "staged"
                assert odns.artifact is not None
                assert odns.artifact.resolved_url == snapshot_url
        log_text = ctx.logger.log_file.read_text(encoding="utf-8")
    assert "wayback_snapshot_found" in log_text
    assert "wayback_rescue_succeeded" in log_text
    assert len(requested_urls) == 5


@pytest.mark.parametrize(
    "spoofed_url",
    [
        "http://127.0.0.1:9999/secret.pdf",
        "http://169.254.169.254/latest/meta-data",
        "file:///etc/passwd",
        "https://93.184.216.34/a\nb.pdf",
    ],
)
def test_wayback_rejects_ssrf_spoofed_snapshot_urls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    spoofed_url: str,
) -> None:
    def _resolver(host: str, port: int) -> tuple[str, ...]:
        _ = port
        if host == "archive.org":
            return ("207.241.224.2",)
        return (host,)

    def _handler(request: httpx.Request) -> httpx.Response:
        _ = request
        payload = {
            "archived_snapshots": {
                "closest": {"available": True, "url": spoofed_url, "status": "200"}
            }
        }
        return httpx.Response(200, text=json.dumps(payload))

    _patch_mock_transport(monkeypatch, _handler)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        download_ctx = DownloadContext(
            runtime=ctx,
            limits=DownloadLimits(max_bytes=1024, timeout_seconds=5.0, max_attempts=1),
            policy=DestinationPolicy(user_agent="RAG-Forge/1.0"),
            delete_retry_seconds=0.1,
            resolver=_resolver,
            wayback_rescue_enabled=True,
        )
        result = lookup_wayback_snapshot("https://dead.example/paper.pdf", download_ctx)
        log_text = ctx.logger.log_file.read_text(encoding="utf-8")
    assert result is None
    assert "wayback_snapshot_refused" in log_text


@pytest.mark.parametrize(
    "raw_body",
    [
        "{not valid json",
        json.dumps({"archived_snapshots": {}}),
        json.dumps(
            {
                "archived_snapshots": {
                    "closest": {"available": False, "url": "https://93.184.216.34/a"}
                }
            }
        ),
        json.dumps(
            {
                "archived_snapshots": {
                    "closest": {
                        "available": True,
                        "url": "https://93.184.216.34/a",
                        "status": "503",
                    }
                }
            }
        ),
    ],
)
def test_wayback_handles_malformed_or_unavailable_responses_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    raw_body: str,
) -> None:
    _patch_mock_transport(monkeypatch, lambda _req: httpx.Response(200, text=raw_body))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        download_ctx = DownloadContext(
            runtime=ctx,
            limits=DownloadLimits(max_bytes=1024, timeout_seconds=5.0, max_attempts=1),
            policy=DestinationPolicy(user_agent="RAG-Forge/1.0"),
            delete_retry_seconds=0.1,
            resolver=lambda _host, _port: ("207.241.224.2",),
            wayback_rescue_enabled=True,
        )
        assert lookup_wayback_snapshot("https://dead.example/paper.pdf", download_ctx) is None


@pytest.mark.parametrize(
    "sensitive_url",
    [
        "https://user:pass@dead.example/paper.pdf",
        "https://dead.example/paper.pdf?api_key=secret123",
        "https://dead.example/paper.pdf?token=abc",
    ],
)
def test_wayback_skips_urls_with_userinfo_or_sensitive_query_params(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    sensitive_url: str,
) -> None:
    called: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        called.append(str(request.url))
        return httpx.Response(200, text="{}")

    _patch_mock_transport(monkeypatch, _handler)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        download_ctx = DownloadContext(
            runtime=ctx,
            limits=DownloadLimits(max_bytes=1024, timeout_seconds=5.0, max_attempts=1),
            policy=DestinationPolicy(user_agent="RAG-Forge/1.0"),
            delete_retry_seconds=0.1,
            resolver=lambda _host, _port: ("207.241.224.2",),
            wayback_rescue_enabled=True,
        )
        assert lookup_wayback_snapshot(sensitive_url, download_ctx) is None
    assert called == []
