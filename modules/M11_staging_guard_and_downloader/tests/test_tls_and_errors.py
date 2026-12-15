import json
import ssl
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from m02_runtime.api import RuntimeContext, open_runtime, redact_contact_email
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.api import open_staging_guard
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    DestinationPolicy,
    DownloadLimits,
    ExtendedFetchResult,
    TargetLink,
)
from m11_staging_guard.downloader import download_with_retries
from m11_staging_guard.stream import DownloadContext, DownloadRequest


@pytest.fixture
def m11_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="cli", cache_root=cache_root)
    with open_runtime(request) as ctx:
        yield ctx


class _NoExtended:
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        _ = target
        return ExtendedFetchResult(status="unavailable", detail="none")


def _assert_no_leaks(text: str) -> None:
    for leaked in ("tok123", "secret.user@example.org", "secret.user%40example.org"):
        assert leaked not in text


def _run_transport_failure(
    m11_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[list[dict[str, object]], str, str]:
    recorded: list[dict[str, object]] = []
    real_client = httpx.Client

    def _fake_client(*args: object, **kwargs: object) -> httpx.Client:
        _ = args
        recorded.append(dict(kwargs))
        return real_client(transport=httpx.MockTransport(lambda _req: httpx.Response(200)))

    err_msg = "TLS failed for https://example.org/doc?token=tok123&email=secret.user%40example.org"

    def _boom(*args: object, **kwargs: object) -> object:
        _ = (args, kwargs)
        raise httpx.ConnectError(err_msg)

    monkeypatch.setattr(httpx, "Client", _fake_client)
    monkeypatch.setattr(real_client, "stream", _boom)
    ctx = DownloadContext(
        runtime=m11_context,
        limits=DownloadLimits(max_bytes=1024, timeout_seconds=5.0, max_attempts=1),
        policy=DestinationPolicy(user_agent="RAG-Forge/1.0 (local research tool)"),
        delete_retry_seconds=0.1,
    )
    req = DownloadRequest(url="https://93.184.216.34/paper.pdf", channel="open_link")
    result = download_with_retries(req, ctx)
    return recorded, result.status, result.failure_reason or ""


def test_downloader_uses_truststore_and_sanitizes_transport_errors(
    m11_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redact_contact_email(m11_context.logger, "secret.user@example.org")
    recorded, status, reason = _run_transport_failure(m11_context, monkeypatch)
    assert recorded[0]["follow_redirects"] is False
    assert recorded[0]["trust_env"] is False
    ssl_ctx = recorded[0]["verify"]
    assert isinstance(ssl_ctx, ssl.SSLContext)
    assert ssl_ctx.verify_mode == ssl.CERT_REQUIRED
    assert type(ssl_ctx).__module__.startswith("truststore")
    assert status == "failed"
    assert "ConnectError" in reason
    _assert_no_leaks(reason)
    log_text = m11_context.logger.log_file.read_text(encoding="utf-8")
    _assert_no_leaks(log_text)
    records = [json.loads(line) for line in log_text.splitlines()]
    assert any(
        r["event"] == "download_transport_failed" and "ConnectError" in r["payload"]["reason"]
        for r in records
    )


def test_staging_guard_logs_failure_reason(
    m11_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    err_msg = "self-signed cert"

    def _boom(*args: object, **kwargs: object) -> object:
        _ = (args, kwargs)
        raise httpx.ConnectError(err_msg)

    monkeypatch.setattr(httpx.Client, "stream", _boom)
    limits = DownloadLimits(max_bytes=1024, timeout_seconds=5.0, max_attempts=1)
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0 (local research tool)")
    target = AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/test"),
        source_kind="academic_paper",
        title="Paper",
        links=(TargetLink(url="https://93.184.216.34/paper.pdf", channel="open_link"),),
    )
    with (
        open_staging_guard(m11_context, limits, policy, _NoExtended()) as guard,
        guard.acquire(target) as outcome,
    ):
        assert outcome.status == "failed"
        assert "ConnectError" in (outcome.failure_reason or "")
    records = [
        json.loads(line)
        for line in m11_context.logger.log_file.read_text(encoding="utf-8").splitlines()
    ]
    staging_failed = [r for r in records if r["event"] == "artifact_staging_failed"]
    assert len(staging_failed) == 1
    assert "ConnectError" in staging_failed[0]["payload"]["reason"]
