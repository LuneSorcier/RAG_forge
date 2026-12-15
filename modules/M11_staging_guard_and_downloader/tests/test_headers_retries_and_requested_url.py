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
    ExtendedAccessPort,
    ExtendedFetchResult,
    StagingSettings,
    TargetLink,
)
from m11_staging_guard.downloader import download_with_retries
from m11_staging_guard.selftest.checks_download import _TestExtendedRoute
from m11_staging_guard.selftest.server import StagingTestServer
from m11_staging_guard.stream import DownloadContext, DownloadRequest, build_request_headers

EXPECTED_ACCEPT: str = (
    "application/pdf,text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
)


def _staging_files(staging_dir: Path) -> list[Path]:
    return [item for item in staging_dir.rglob("*") if item.is_file()]


def _patch_mock_client(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    recorded_requests: list[httpx.Request],
) -> None:
    real_client = httpx.Client

    def _handler(request: httpx.Request) -> httpx.Response:
        recorded_requests.append(request)
        return httpx.Response(status_code)

    def _fake_client(*args: object, **kwargs: object) -> httpx.Client:
        _ = (args, kwargs)
        return real_client(transport=httpx.MockTransport(_handler))

    monkeypatch.setattr(httpx, "Client", _fake_client)


def test_build_request_headers_includes_defaults_and_preserves_overrides() -> None:
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0")
    defaults = build_request_headers(policy, ())
    assert defaults == {
        "User-Agent": "RAG-Forge/1.0",
        "Accept": EXPECTED_ACCEPT,
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "no-cache",
    }
    overridden = build_request_headers(
        policy,
        (("User-Agent", "Browser/2.0"), ("Referer", "https://example.org/page")),
    )
    assert overridden == {
        "User-Agent": "Browser/2.0",
        "Accept": EXPECTED_ACCEPT,
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "no-cache",
        "Referer": "https://example.org/page",
    }


@pytest.mark.parametrize("status_code", [403, 404, 304])
def test_permanent_http_statuses_fail_fast_without_retries_or_leftovers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
) -> None:
    recorded: list[httpx.Request] = []
    _patch_mock_client(monkeypatch, status_code, recorded)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        download_ctx = DownloadContext(
            runtime=ctx,
            limits=DownloadLimits(max_bytes=1024, timeout_seconds=5.0, max_attempts=3),
            policy=DestinationPolicy(user_agent="RAG-Forge/1.0"),
            delete_retry_seconds=0.1,
        )
        req = DownloadRequest(url="https://93.184.216.34/paper.pdf", channel="open_link")
        result = download_with_retries(req, download_ctx)
        assert _staging_files(ctx.paths.staging_dir) == []
    assert result.status == "failed"
    assert result.retryable is False
    assert result.attempts_used == 1
    assert len(recorded) == 1
    assert recorded[0].headers["accept"] == EXPECTED_ACCEPT
    assert recorded[0].headers["accept-language"] == "en-US,en;q=0.9"
    assert recorded[0].headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("status_code", [408, 429, 500, 503])
def test_transient_http_statuses_retry_and_leave_no_staged_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
) -> None:
    recorded: list[httpx.Request] = []
    _patch_mock_client(monkeypatch, status_code, recorded)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        download_ctx = DownloadContext(
            runtime=ctx,
            limits=DownloadLimits(max_bytes=1024, timeout_seconds=5.0, max_attempts=3),
            policy=DestinationPolicy(user_agent="RAG-Forge/1.0"),
            delete_retry_seconds=0.1,
        )
        req = DownloadRequest(url="https://93.184.216.34/paper.pdf", channel="open_link")
        result = download_with_retries(req, download_ctx)
        assert _staging_files(ctx.paths.staging_dir) == []
    assert result.status == "failed"
    assert result.attempts_used == 3
    assert len(recorded) == 3


def test_staged_artifact_populates_requested_url_on_direct_and_redirected_downloads(
    tmp_path: Path,
) -> None:
    server = StagingTestServer()
    server.start()
    try:
        with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
            write_section(ctx, "staging", StagingSettings(delete_retry_seconds=0.1))
            limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=2)
            policy = DestinationPolicy(
                user_agent="RAG-Forge/1.0",
                allowed_loopback_ports=(server.port,),
            )
            direct_target = AcquisitionTarget(
                canonical_id=CanonicalSourceId("doi:10.1000/direct"),
                source_kind="academic_paper",
                title="Direct",
                links=(TargetLink(url=f"{server.base_url}/normal.pdf", channel="open_link"),),
            )
            ext_target = AcquisitionTarget(
                canonical_id=CanonicalSourceId("doi:10.1000/ext"),
                source_kind="academic_paper",
                title="Extended",
                links=(TargetLink(url=f"{server.base_url}/always-fail.pdf", channel="open_link"),),
            )
            with open_staging_guard(
                ctx, limits, policy, _TestExtendedRoute(server.base_url)
            ) as guard:
                with guard.acquire(direct_target) as direct_out:
                    assert direct_out.artifact is not None
                    assert direct_out.artifact.requested_url == f"{server.base_url}/normal.pdf"
                    assert direct_out.artifact.resolved_url == f"{server.base_url}/normal.pdf"
                with guard.acquire(ext_target) as ext_out:
                    assert ext_out.artifact is not None
                    assert ext_out.artifact.requested_url == f"{server.base_url}/ext-redirect"
                    assert ext_out.artifact.resolved_url == f"{server.base_url}/ext-final.pdf"
            assert _staging_files(ctx.paths.staging_dir) == []
    finally:
        server.stop()


def test_allow_extended_false_skips_extended_access_on_failure(tmp_path: Path) -> None:
    server = StagingTestServer()
    server.start()
    calls: list[CanonicalSourceId] = []

    class _SpyExtended(ExtendedAccessPort):
        def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
            calls.append(target.canonical_id)
            return ExtendedFetchResult(status="unavailable", detail="not expected")

    try:
        with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
            write_section(ctx, "staging", StagingSettings(delete_retry_seconds=0.1))
            limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=1)
            policy = DestinationPolicy(
                user_agent="RAG-Forge/1.0",
                allowed_loopback_ports=(server.port,),
            )
            target = AcquisitionTarget(
                canonical_id=CanonicalSourceId("doi:10.1000/no-ext"),
                source_kind="academic_paper",
                title="No Extended",
                links=(TargetLink(url=f"{server.base_url}/always-fail.pdf", channel="open_link"),),
                allow_extended=False,
            )
            with (
                open_staging_guard(ctx, limits, policy, _SpyExtended()) as guard,
                guard.acquire(target) as outcome,
            ):
                assert outcome.status == "failed"
            assert calls == []
            assert _staging_files(ctx.paths.staging_dir) == []
    finally:
        server.stop()


def test_staged_file_deleted_when_exception_occurs_before_yield(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = StagingTestServer()
    server.start()
    try:
        with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
            write_section(ctx, "staging", StagingSettings(delete_retry_seconds=0.1))
            limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=1)
            policy = DestinationPolicy(
                user_agent="RAG-Forge/1.0",
                allowed_loopback_ports=(server.port,),
            )
            target = AcquisitionTarget(
                canonical_id=CanonicalSourceId("doi:10.1000/post-stream-err"),
                source_kind="academic_paper",
                title="Post Stream Error",
                links=(TargetLink(url=f"{server.base_url}/normal.pdf", channel="open_link"),),
            )
            with open_staging_guard(
                ctx, limits, policy, _TestExtendedRoute(server.base_url)
            ) as guard:
                monkeypatch.setattr(
                    "m11_staging_guard.guard._artifact_from_attempt",
                    lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
                )
                with pytest.raises(RuntimeError, match="boom"), guard.acquire(target):
                    pass
                assert _staging_files(ctx.paths.staging_dir) == []
                monkeypatch.undo()
                with guard.acquire(target) as recovered:
                    assert recovered.status == "staged"
            assert _staging_files(ctx.paths.staging_dir) == []
    finally:
        server.stop()
