import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

import pytest

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import Cancelled, CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.api import NoExtendedAccess, limits_from_settings, open_staging_guard
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    BuildFolderBusy,
    DestinationPolicy,
    DownloadLimits,
    StagingDeleteFailed,
    StagingGuard,
    StagingSettings,
    TargetLink,
)
from m11_staging_guard.selftest.server import StagingTestServer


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


def _sample_target(url: str) -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/lifecycle"),
        source_kind="academic_paper",
        title="Lifecycle Paper",
        links=(TargetLink(url=url, channel="open_link"),),
    )


def _staging_files(context: RuntimeContext) -> list[Path]:
    return [item for item in context.paths.staging_dir.rglob("*") if item.is_file()]


def _cross_process_lock_probe(repo_root: Path) -> subprocess.CompletedProcess[str]:
    root_repr = repr(str(repo_root))
    lines = (
        "from pathlib import Path",
        "from m02_runtime.api import open_runtime",
        "from m02_runtime.contracts import RuntimeOpenRequest",
        "from m11_staging_guard.api import (",
        "    NoExtendedAccess,",
        "    limits_from_settings,",
        "    open_staging_guard,",
        ")",
        "from m11_staging_guard.contracts import BuildFolderBusy, DestinationPolicy",
        f"req = RuntimeOpenRequest(repo_root=Path({root_repr}), process_kind='selftest')",
        "with open_runtime(req) as ctx:",
        "    try:",
        "        with open_staging_guard(",
        "            ctx,",
        "            limits_from_settings(ctx),",
        "            DestinationPolicy(user_agent='Probe/1.0'),",
        "            NoExtendedAccess(),",
        "        ):",
        "            raise SystemExit(2)",
        "    except BuildFolderBusy as err:",
        "        print(err)",
        "        raise SystemExit(0)",
    )
    return subprocess.run(
        [sys.executable, "-c", "\n".join(lines)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


def test_limits_from_settings_reads_runtime_config(runtime_context: RuntimeContext) -> None:
    limits = limits_from_settings(runtime_context)
    assert limits == DownloadLimits(
        max_bytes=1024 * 1024,
        timeout_seconds=1.5,
        max_attempts=3,
    )


def test_startup_sweep_removes_leftover_files_and_dirs(runtime_context: RuntimeContext) -> None:
    nested = runtime_context.paths.staging_dir / "nested"
    nested.mkdir(parents=True, exist_ok=True)
    leftover = nested / "crash-leftover.pdf"
    leftover.write_bytes(b"orphaned raw bytes")

    limits = limits_from_settings(runtime_context)
    policy = DestinationPolicy(user_agent="RAG-Forge-Test/1.0")
    with open_staging_guard(runtime_context, limits, policy, NoExtendedAccess()):
        assert not leftover.exists()
        assert not nested.exists()
        assert _staging_files(runtime_context) == []


def test_second_guard_is_refused_in_process_and_cross_process(
    runtime_context: RuntimeContext,
) -> None:
    limits = limits_from_settings(runtime_context)
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0 (test)")
    with open_staging_guard(runtime_context, limits, policy, NoExtendedAccess()):
        with (
            pytest.raises(BuildFolderBusy, match="Another build is using this app folder"),
            open_staging_guard(runtime_context, limits, policy, NoExtendedAccess()),
        ):
            pass

        completed = _cross_process_lock_probe(runtime_context.paths.repo_root)
        assert completed.returncode == 0
        assert "Another build is using this app folder" in completed.stdout


def _acquire_and_crash(guard: StagingGuard, target: AcquisitionTarget) -> None:
    with guard.acquire(target) as outcome:
        assert outcome.status == "staged"
        assert outcome.artifact is not None
        assert outcome.artifact.path.is_file()
        crash_msg = "simulated processing crash"
        raise RuntimeError(crash_msg)


def test_crash_during_processing_deletes_staged_file(
    runtime_context: RuntimeContext,
    test_server: StagingTestServer,
) -> None:
    limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=2)
    policy = DestinationPolicy(
        user_agent="RAG-Forge/1.0 (test)",
        allowed_loopback_ports=(test_server.port,),
    )
    target = _sample_target(f"{test_server.base_url}/normal.pdf")
    with (
        open_staging_guard(runtime_context, limits, policy, NoExtendedAccess()) as guard,
        pytest.raises(RuntimeError, match="simulated processing crash"),
    ):
        _acquire_and_crash(guard, target)
    assert _staging_files(runtime_context) == []


def _acquire_while_locking_file(
    guard: StagingGuard,
    target: AcquisitionTarget,
    staging_dir: Path,
    held: list[BinaryIO],
    recorded_paths: list[Path],
) -> None:
    with guard.acquire(target) as outcome:
        assert outcome.status == "staged"
        assert outcome.artifact is not None
        recorded_paths.append(outcome.artifact.path)
        if os.name == "nt":
            held.append(outcome.artifact.path.open("rb"))
        else:
            staging_dir.chmod(0o500)


def test_undeletable_raw_file_raises_staging_delete_failed_naming_file(
    runtime_context: RuntimeContext,
    test_server: StagingTestServer,
) -> None:
    limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=2)
    policy = DestinationPolicy(
        user_agent="RAG-Forge/1.0 (test)",
        allowed_loopback_ports=(test_server.port,),
    )
    target = _sample_target(f"{test_server.base_url}/normal.pdf")
    held: list[BinaryIO] = []
    recorded_paths: list[Path] = []
    staging_dir = runtime_context.paths.staging_dir
    try:
        with open_staging_guard(runtime_context, limits, policy, NoExtendedAccess()) as guard:
            with pytest.raises(StagingDeleteFailed) as exc_info:
                _acquire_while_locking_file(guard, target, staging_dir, held, recorded_paths)
            staged_path = recorded_paths[0]
            assert exc_info.value.path == staged_path
            assert str(staged_path) in str(exc_info.value)
            assert str(exc_info.value).startswith("Cannot delete the raw file ")
    finally:
        for handle in held:
            handle.close()
        if os.name != "nt":
            staging_dir.chmod(0o700)

    with open_staging_guard(runtime_context, limits, policy, NoExtendedAccess()):
        assert _staging_files(runtime_context) == []


def _acquire_cancelled(guard: StagingGuard, target: AcquisitionTarget) -> None:
    with guard.acquire(target):
        pass


def test_cancellation_and_nested_lease_refusal(
    runtime_context: RuntimeContext,
    test_server: StagingTestServer,
) -> None:
    limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=2)
    policy = DestinationPolicy(
        user_agent="RAG-Forge/1.0 (test)",
        allowed_loopback_ports=(test_server.port,),
    )
    target = _sample_target(f"{test_server.base_url}/normal.pdf")
    with (
        open_staging_guard(runtime_context, limits, policy, NoExtendedAccess()) as guard,
        guard.acquire(target) as outer,
    ):
        assert outer.status == "staged"
        with pytest.raises(RuntimeError, match="one staged artifact lease"):
            _acquire_cancelled(guard, target)

    runtime_context.cancel.cancel()
    with (
        open_staging_guard(runtime_context, limits, policy, NoExtendedAccess()) as guard,
        pytest.raises(Cancelled),
    ):
        _acquire_cancelled(guard, target)
    assert _staging_files(runtime_context) == []
