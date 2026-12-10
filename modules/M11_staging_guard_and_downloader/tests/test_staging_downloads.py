import hashlib
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.api import NoExtendedAccess, limits_from_settings, open_staging_guard
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    DestinationPolicy,
    DownloadLimits,
    StagingSettings,
    TargetLink,
    TargetLinkChannel,
)
from m11_staging_guard.selftest.server import (
    HUGE_TOTAL_BYTES,
    NORMAL_PAYLOAD,
    StagingTestServer,
)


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


def _sample_target(
    urls: tuple[str, ...],
    channel: TargetLinkChannel = "open_link",
) -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/sample"),
        source_kind="academic_paper",
        title="Sample Paper",
        doi="10.1000/sample",
        links=tuple(TargetLink(url=url, channel=channel) for url in urls),
    )


def _staging_files(context: RuntimeContext) -> list[Path]:
    return [item for item in context.paths.staging_dir.rglob("*") if item.is_file()]


def test_normal_download_verifies_sha256_user_agent_and_deletes_on_exit(
    runtime_context: RuntimeContext,
    test_server: StagingTestServer,
) -> None:
    limits = limits_from_settings(runtime_context)
    policy = DestinationPolicy(
        user_agent="RAG-Forge/1.0 (test)",
        allowed_loopback_ports=(test_server.port,),
    )
    target = _sample_target((f"{test_server.base_url}/normal.pdf",))
    expected_sha = hashlib.sha256(NORMAL_PAYLOAD).hexdigest()

    staged_path: Path | None = None
    with (
        open_staging_guard(runtime_context, limits, policy, NoExtendedAccess()) as guard,
        guard.acquire(target) as outcome,
    ):
        assert outcome.status == "staged"
        assert outcome.artifact is not None
        staged_path = outcome.artifact.path
        assert staged_path.is_file()
        assert staged_path.suffix == ".pdf"
        assert staged_path.read_bytes() == NORMAL_PAYLOAD
        assert outcome.artifact.byte_size == len(NORMAL_PAYLOAD)
        assert outcome.artifact.sha256_hex == expected_sha
        assert outcome.artifact.acquisition_channel == "open_link"
        assert outcome.artifact.content_type_header == "application/pdf"
        assert outcome.artifact.attempts_used == 1

    assert staged_path is not None
    assert not staged_path.exists()
    assert _staging_files(runtime_context) == []
    assert test_server.hits("/normal.pdf")[0].user_agent == "RAG-Forge/1.0 (test)"


def test_streaming_and_declared_byte_limits_stop_early_and_leave_no_file(
    runtime_context: RuntimeContext,
    test_server: StagingTestServer,
) -> None:
    limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=3)
    policy = DestinationPolicy(
        user_agent="RAG-Forge/1.0 (test)",
        allowed_loopback_ports=(test_server.port,),
    )
    with open_staging_guard(runtime_context, limits, policy, NoExtendedAccess()) as guard:
        with guard.acquire(_sample_target((f"{test_server.base_url}/huge.bin",))) as outcome:
            assert outcome.status == "exceeded_byte_limit"
            assert outcome.artifact is None
        assert test_server.huge_bytes_sent < HUGE_TOTAL_BYTES
        assert _staging_files(runtime_context) == []

        with guard.acquire(
            _sample_target((f"{test_server.base_url}/huge-declared.bin",))
        ) as outcome:
            assert outcome.status == "exceeded_byte_limit"
            assert outcome.artifact is None
        assert _staging_files(runtime_context) == []


def test_stalled_and_drip_servers_time_out_promptly(
    runtime_context: RuntimeContext,
    test_server: StagingTestServer,
) -> None:
    limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=0.8, max_attempts=3)
    policy = DestinationPolicy(
        user_agent="RAG-Forge/1.0 (test)",
        allowed_loopback_ports=(test_server.port,),
    )
    with open_staging_guard(runtime_context, limits, policy, NoExtendedAccess()) as guard:
        started = time.monotonic()
        with guard.acquire(_sample_target((f"{test_server.base_url}/stalled.pdf",))) as outcome:
            assert outcome.status == "timed_out"
            assert outcome.artifact is None
        assert time.monotonic() - started < 2.5

        started = time.monotonic()
        with guard.acquire(_sample_target((f"{test_server.base_url}/drip.pdf",))) as outcome:
            assert outcome.status == "timed_out"
            assert outcome.artifact is None
        assert time.monotonic() - started < 2.5
        assert _staging_files(runtime_context) == []


def test_retries_failing_link_and_falls_back_to_second_open_link(
    runtime_context: RuntimeContext,
    test_server: StagingTestServer,
) -> None:
    limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=3)
    policy = DestinationPolicy(
        user_agent="RAG-Forge/1.0 (test)",
        allowed_loopback_ports=(test_server.port,),
    )
    with open_staging_guard(runtime_context, limits, policy, NoExtendedAccess()) as guard:
        with guard.acquire(_sample_target((f"{test_server.base_url}/always-fail.pdf",))) as outcome:
            assert outcome.status == "failed"
            assert outcome.artifact is None
        assert len(test_server.hits("/always-fail.pdf")) == 3

        target = AcquisitionTarget(
            canonical_id=CanonicalSourceId("doi:10.1000/second"),
            source_kind="academic_paper",
            title="Second Link Paper",
            links=(
                TargetLink(url=f"{test_server.base_url}/always-fail.pdf", channel="open_link"),
                TargetLink(url=f"{test_server.base_url}/flaky.pdf", channel="open_access_locator"),
            ),
        )
        with guard.acquire(target) as outcome:
            assert outcome.status == "staged"
            assert outcome.artifact is not None
            assert outcome.artifact.acquisition_channel == "open_access_locator"
            assert outcome.artifact.attempts_used == 5
        assert _staging_files(runtime_context) == []


def test_refuses_private_network_unallowed_loopback_and_bad_redirects(
    runtime_context: RuntimeContext,
    test_server: StagingTestServer,
) -> None:
    limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=2)
    strict_policy = DestinationPolicy(user_agent="RAG-Forge/1.0 (test)")
    with open_staging_guard(runtime_context, limits, strict_policy, NoExtendedAccess()) as guard:
        with guard.acquire(_sample_target(("http://192.168.1.10/paper.pdf",))) as outcome:
            assert outcome.status == "failed"
            assert outcome.artifact is None
        with guard.acquire(_sample_target((f"{test_server.base_url}/normal.pdf",))) as outcome:
            assert outcome.status == "failed"
            assert outcome.artifact is None
        assert len(test_server.hits("/normal.pdf")) == 0

    allow_policy = DestinationPolicy(
        user_agent="RAG-Forge/1.0 (test)",
        allowed_loopback_ports=(test_server.port,),
    )
    with open_staging_guard(runtime_context, limits, allow_policy, NoExtendedAccess()) as guard:
        with guard.acquire(
            _sample_target((f"{test_server.base_url}/redirect-private",))
        ) as outcome:
            assert outcome.status == "failed"
            assert outcome.artifact is None
        with guard.acquire(_sample_target((f"{test_server.base_url}/redirect-loop",))) as outcome:
            assert outcome.status == "failed"
            assert outcome.artifact is None
        assert _staging_files(runtime_context) == []
