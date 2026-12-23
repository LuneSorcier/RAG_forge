import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest
from pydantic import SecretStr

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.api import open_staging_guard
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    DestinationPolicy,
    DownloadLimits,
    ExtendedAccessPort,
    ExtendedFetchResult,
    LocalFileSpec,
    SessionCookie,
    StagingSettings,
    TargetLink,
)
from m11_staging_guard.selftest.server import (
    EXPECTED_COOKIE_TOKEN,
    EXTENDED_PAYLOAD,
    StagingTestServer,
)


class _FakeExtendedAdapter(ExtendedAccessPort):
    def __init__(self, result: ExtendedFetchResult) -> None:
        self._result = result
        self.calls: int = 0

    @override
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        assert target.canonical_id
        self.calls += 1
        return self._result


@pytest.fixture
def test_server() -> Iterator[StagingTestServer]:
    server = StagingTestServer()
    server.start()
    try:
        yield server
    finally:
        server.stop()


@pytest.fixture
def runtime_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        write_section(
            context,
            "staging",
            StagingSettings(
                max_bytes=1024 * 1024,
                timeout_seconds=1.5,
                max_attempts=3,
                delete_retry_seconds=0.15,
            ),
        )
        yield context


def _target(urls: tuple[str, ...]) -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/extended"),
        source_kind="academic_paper",
        title="Extended Paper",
        doi="10.1000/extended",
        links=tuple(TargetLink(url=url, channel="open_link") for url in urls),
    )


def _staging_files(context: RuntimeContext) -> list[Path]:
    return [item for item in context.paths.staging_dir.rglob("*") if item.is_file()]


def _cookie_extended_adapter(base_url: str) -> _FakeExtendedAdapter:
    return _FakeExtendedAdapter(
        ExtendedFetchResult(
            status="resolved_url",
            resolved_url=f"{base_url}/ext-redirect",
            cookies=(
                SessionCookie(
                    name="session_tok",
                    value=SecretStr(EXPECTED_COOKIE_TOKEN),
                    domain="127.0.0.1",
                    path="/",
                ),
            ),
            request_headers=(
                ("User-Agent", "Browser-Extended/2.0"),
                ("Referer", f"{base_url}/portal"),
            ),
            detail="resolved via test adapter",
        )
    )


def test_extended_access_preserves_cookies_across_redirect_and_redacts_logs(
    runtime_context: RuntimeContext,
    test_server: StagingTestServer,
) -> None:
    limits = DownloadLimits(max_bytes=1048576, timeout_seconds=5.0, max_attempts=2)
    policy = DestinationPolicy(
        user_agent="RAG-Forge/1.0 (test)",
        allowed_loopback_ports=(test_server.port,),
    )
    extended = _cookie_extended_adapter(test_server.base_url)
    target = _target((f"{test_server.base_url}/always-fail.pdf",))
    expected_sha = hashlib.sha256(EXTENDED_PAYLOAD).hexdigest()

    with (
        open_staging_guard(runtime_context, limits, policy, extended) as guard,
        guard.acquire(target) as outcome,
    ):
        assert outcome.status == "staged"
        assert outcome.artifact is not None
        assert outcome.artifact.acquisition_channel == "extended_access"
        assert outcome.artifact.resolved_url == f"{test_server.base_url}/ext-final.pdf"
        assert outcome.artifact.sha256_hex == expected_sha
        assert outcome.artifact.path.read_bytes() == EXTENDED_PAYLOAD

    assert extended.calls == 1
    assert _staging_files(runtime_context) == []
    assert test_server.hits("/ext-final.pdf")[0].user_agent == "Browser-Extended/2.0"
    for log_file in runtime_context.paths.app_runtime_logs_dir.rglob("*.jsonl"):
        assert EXPECTED_COOKIE_TOKEN not in log_file.read_text(encoding="utf-8")


def test_extended_access_handoff_deferred_and_unavailable_outcomes(
    runtime_context: RuntimeContext,
) -> None:
    limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=2)
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0 (test)")
    target = _target(())

    deferred_port = _FakeExtendedAdapter(
        ExtendedFetchResult(status="handoff_deferred", detail="sign-in required")
    )
    with (
        open_staging_guard(runtime_context, limits, policy, deferred_port) as guard,
        guard.acquire(target) as outcome,
    ):
        assert outcome.status == "deferred_human"
        assert outcome.artifact is None

    unavailable_port = _FakeExtendedAdapter(
        ExtendedFetchResult(status="error", detail="adapter failure")
    )
    with (
        open_staging_guard(runtime_context, limits, policy, unavailable_port) as guard,
        guard.acquire(target) as outcome,
    ):
        assert outcome.status == "unavailable"
        assert outcome.artifact is None


def _write_incoming(runtime_context: RuntimeContext, name: str, payload: bytes) -> LocalFileSpec:
    incoming_dir = runtime_context.paths.repo_root / "var" / "incoming"
    incoming_dir.mkdir(parents=True, exist_ok=True)
    incoming_file = incoming_dir / name
    incoming_file.write_bytes(payload)
    return LocalFileSpec(
        path=incoming_file,
        ext=".pdf",
        size_bytes=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
        source_uri="tg://docs_bot/msg/42",
    )


def _forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def _fail_call(*_args: object, **_kwargs: object) -> object:
        msg = "HTTP and SSRF paths must not run for local_file"
        raise AssertionError(msg)

    monkeypatch.setattr("m11_staging_guard.guard.download_with_retries", _fail_call)
    monkeypatch.setattr("m11_staging_guard.destination.resolve_host_addresses", _fail_call)


def test_local_file_stages_copy_preserves_incoming_and_skips_http(
    runtime_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_network(monkeypatch)
    payload = b"%PDF-1.7\nlocal telegram cached bytes\n%%EOF\n"
    spec = _write_incoming(runtime_context, "cached.pdf", payload)
    limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=2)
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0 (test)")
    extended = _FakeExtendedAdapter(
        ExtendedFetchResult(status="local_file", local_file=spec, detail="telegram cache hit")
    )

    with (
        open_staging_guard(runtime_context, limits, policy, extended) as guard,
        guard.acquire(_target(())) as outcome,
    ):
        assert outcome.status == "staged"
        assert outcome.artifact is not None
        assert outcome.artifact.acquisition_channel == "extended_access"
        assert outcome.artifact.resolved_url == "tg://docs_bot/msg/42"
        assert outcome.artifact.sha256_hex == spec.sha256
        assert outcome.artifact.byte_size == len(payload)
        assert outcome.artifact.path.suffix == ".pdf"
        assert outcome.artifact.path.parent == runtime_context.paths.staging_dir
        assert outcome.artifact.path.resolve() != spec.path.resolve()
        assert outcome.artifact.path.read_bytes() == payload

    assert _staging_files(runtime_context) == []
    assert spec.path.is_file()
    assert spec.path.read_bytes() == payload


def test_local_file_missing_oversize_and_sha_mismatch_fail_safely(
    runtime_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_network(monkeypatch)
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0 (test)")
    limits = DownloadLimits(max_bytes=32, timeout_seconds=5.0, max_attempts=2)
    missing_spec = LocalFileSpec(
        path=runtime_context.paths.repo_root / "var" / "incoming" / "missing.pdf",
        ext=".pdf",
        size_bytes=10,
        sha256="a" * 64,
        source_uri="tg://docs_bot/msg/1",
    )
    oversize_spec = _write_incoming(runtime_context, "big.pdf", b"x" * 64)
    bad_sha_base = _write_incoming(runtime_context, "badsha.pdf", b"small-body")
    bad_sha_spec = bad_sha_base.model_copy(update={"sha256": "0" * 64})
    cases = (
        (missing_spec, "failed"),
        (oversize_spec, "exceeded_byte_limit"),
        (bad_sha_spec, "failed"),
    )
    for spec, expected_status in cases:
        port = _FakeExtendedAdapter(
            ExtendedFetchResult(status="local_file", local_file=spec, detail="test")
        )
        with (
            open_staging_guard(runtime_context, limits, policy, port) as guard,
            guard.acquire(_target(())) as outcome,
        ):
            assert outcome.status == expected_status
            assert outcome.artifact is None
        assert _staging_files(runtime_context) == []
    assert oversize_spec.path.is_file()
    assert bad_sha_base.path.is_file()


def test_local_file_rejects_traversal_and_directory_targets(
    runtime_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_network(monkeypatch)
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0 (test)")
    limits = DownloadLimits(max_bytes=1024, timeout_seconds=5.0, max_attempts=2)
    incoming = runtime_context.paths.repo_root / "var" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    outside = runtime_context.paths.repo_root / "var" / "outside.pdf"
    outside.write_bytes(b"secret")
    subdir = incoming / "folder.pdf"
    subdir.mkdir()
    traversal = LocalFileSpec(
        path=incoming / ".." / "outside.pdf",
        ext=".pdf",
        size_bytes=6,
        sha256=hashlib.sha256(b"secret").hexdigest(),
        source_uri="tg://docs_bot/msg/9",
    )
    dir_spec = LocalFileSpec(
        path=subdir,
        ext=".pdf",
        size_bytes=6,
        sha256=hashlib.sha256(b"secret").hexdigest(),
        source_uri="tg://docs_bot/msg/10",
    )
    for spec in (traversal, dir_spec):
        port = _FakeExtendedAdapter(
            ExtendedFetchResult(status="local_file", local_file=spec, detail="bad")
        )
        with (
            open_staging_guard(runtime_context, limits, policy, port) as guard,
            guard.acquire(_target(())) as outcome,
        ):
            assert outcome.status == "failed"
            assert outcome.artifact is None
        assert _staging_files(runtime_context) == []
