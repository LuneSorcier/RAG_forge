import hashlib
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest
from pydantic import ValidationError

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
    StagingGuard,
    StagingSettings,
)
from m11_staging_guard.guard import ActiveLeaseError

EXPECTED_BYTES: bytes = b"%PDF-1.7\nadversarial test payload\n%%EOF\n"


def _expected_sha() -> str:
    return hashlib.sha256(EXPECTED_BYTES).hexdigest()


class _StaticExtended(ExtendedAccessPort):
    def __init__(self, result: ExtendedFetchResult) -> None:
        self._result = result

    @override
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        assert target.canonical_id
        return self._result


@pytest.fixture
def runtime_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        write_section(
            context,
            "staging",
            StagingSettings(
                max_bytes=1024 * 1024,
                timeout_seconds=2.0,
                max_attempts=2,
                delete_retry_seconds=0.1,
            ),
        )
        yield context


def _target() -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/adversarial"),
        source_kind="academic_paper",
        title="Adversarial Paper",
        authors=("Security Auditor",),
        publication_year=2025,
    )


def _staging_files(context: RuntimeContext) -> list[Path]:
    return [item for item in context.paths.staging_dir.rglob("*") if item.is_file()]


def _create_dir_link(link_path: Path, target_dir: Path) -> bool:
    try:
        link_path.symlink_to(target_dir, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            return False
        comspec = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
        completed = subprocess.run(
            [comspec, "/c", "mklink", "/J", str(link_path), str(target_dir)],
            capture_output=True,
            check=False,
        )
        return completed.returncode == 0
    return True


def _assert_rejected(
    runtime_context: RuntimeContext,
    spec: LocalFileSpec,
    expected_status: str = "failed",
    max_bytes: int = 1024,
) -> None:
    limits = DownloadLimits(max_bytes=max_bytes, timeout_seconds=2.0, max_attempts=2)
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0 (test)")
    port = _StaticExtended(ExtendedFetchResult(status="local_file", local_file=spec, detail="adv"))
    with (
        open_staging_guard(runtime_context, limits, policy, port) as guard,
        guard.acquire(_target()) as outcome,
    ):
        assert outcome.status == expected_status
        assert outcome.artifact is None
    assert _staging_files(runtime_context) == []


def test_local_file_rejects_dir_link_and_escape_via_ancestor_link(
    runtime_context: RuntimeContext,
) -> None:
    incoming = runtime_context.paths.repo_root / "var" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    outside_dir = runtime_context.paths.repo_root / "outside_dir"
    outside_dir.mkdir()
    outside_file = outside_dir / "secret.pdf"
    outside_file.write_bytes(EXPECTED_BYTES)
    link_dir = incoming / "escape_link"
    created = _create_dir_link(link_dir, outside_dir)
    assert created

    direct_link_spec = LocalFileSpec(
        path=link_dir,
        ext=".pdf",
        size_bytes=len(EXPECTED_BYTES),
        sha256=_expected_sha(),
        source_uri="tg://bot/1",
    )
    via_link_spec = LocalFileSpec(
        path=link_dir / "secret.pdf",
        ext=".pdf",
        size_bytes=len(EXPECTED_BYTES),
        sha256=_expected_sha(),
        source_uri="tg://bot/2",
    )
    _assert_rejected(runtime_context, direct_link_spec)
    _assert_rejected(runtime_context, via_link_spec)
    assert outside_file.read_bytes() == EXPECTED_BYTES


def test_local_file_rejects_internal_junction_relative_and_outside_paths(
    runtime_context: RuntimeContext,
) -> None:
    incoming = runtime_context.paths.repo_root / "var" / "incoming"
    real_sub = incoming / "real_sub"
    real_sub.mkdir(parents=True, exist_ok=True)
    real_file = real_sub / "doc.pdf"
    real_file.write_bytes(EXPECTED_BYTES)
    internal_link = incoming / "alias_sub"
    assert _create_dir_link(internal_link, real_sub)
    outside_file = runtime_context.paths.repo_root / "config" / "outside.pdf"
    outside_file.parent.mkdir(parents=True, exist_ok=True)
    outside_file.write_bytes(EXPECTED_BYTES)

    cases = (
        internal_link / "doc.pdf",
        outside_file,
        Path("var/incoming/real_sub/doc.pdf"),
        incoming / "real_sub" / ".." / "real_sub" / "doc.pdf",
    )
    for bad_path in cases:
        spec = LocalFileSpec(
            path=bad_path,
            ext=".pdf",
            size_bytes=len(EXPECTED_BYTES),
            sha256=_expected_sha(),
            source_uri="tg://bot/3",
        )
        _assert_rejected(runtime_context, spec)


def test_local_file_rejects_lying_size_and_actual_disk_oversize(
    runtime_context: RuntimeContext,
) -> None:
    incoming = runtime_context.paths.repo_root / "var" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    big_file = incoming / "lying_big.pdf"
    big_bytes = b"A" * 128
    big_file.write_bytes(big_bytes)
    lying_big = LocalFileSpec(
        path=big_file,
        ext=".pdf",
        size_bytes=16,
        sha256=hashlib.sha256(big_bytes).hexdigest(),
        source_uri="tg://bot/4",
    )
    _assert_rejected(
        runtime_context, lying_big, expected_status="exceeded_byte_limit", max_bytes=32
    )

    mismatch_spec = LocalFileSpec(
        path=big_file,
        ext=".pdf",
        size_bytes=64,
        sha256=hashlib.sha256(big_bytes).hexdigest(),
        source_uri="tg://bot/5",
    )
    _assert_rejected(runtime_context, mismatch_spec, expected_status="failed", max_bytes=256)


def _nested_acquire(guard: StagingGuard) -> None:
    with guard.acquire(_target()):
        pass


def test_local_file_cleans_staging_on_exception_and_enforces_single_lease(
    runtime_context: RuntimeContext,
) -> None:
    incoming = runtime_context.paths.repo_root / "var" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    cached = incoming / "paper.pdf"
    cached.write_bytes(EXPECTED_BYTES)
    spec = LocalFileSpec(
        path=cached,
        ext=".pdf",
        size_bytes=len(EXPECTED_BYTES),
        sha256=_expected_sha(),
        source_uri="tg://bot/6",
    )
    limits = DownloadLimits(max_bytes=1024, timeout_seconds=2.0, max_attempts=2)
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0 (test)")
    port = _StaticExtended(ExtendedFetchResult(status="local_file", local_file=spec, detail="ok"))

    def _run_consumer() -> None:
        with (
            open_staging_guard(runtime_context, limits, policy, port) as guard,
            guard.acquire(_target()) as outcome,
        ):
            assert outcome.status == "staged"
            assert outcome.artifact is not None
            with pytest.raises(ActiveLeaseError):
                _nested_acquire(guard)
            msg = "consumer boom"
            raise RuntimeError(msg)

    with pytest.raises(RuntimeError, match="consumer boom"):
        _run_consumer()

    assert _staging_files(runtime_context) == []
    assert cached.is_file()
    assert cached.read_bytes() == EXPECTED_BYTES


def test_local_file_spec_rejects_control_chars_and_non_ascii_hex() -> None:
    with pytest.raises(ValidationError):
        LocalFileSpec(
            path=Path("C:/incoming/bad\nfile.pdf"),
            ext=".pdf",
            size_bytes=10,
            sha256="a" * 64,
            source_uri="tg://bot/7",
        )
    with pytest.raises(ValidationError):
        LocalFileSpec(
            path=Path("C:/incoming/ok.pdf"),
            ext=".pdf",
            size_bytes=10,
            sha256="\u0661" * 64,
            source_uri="tg://bot/7",
        )
    with pytest.raises(ValidationError):
        LocalFileSpec(
            path=Path("C:/incoming/ok.pdf"),
            ext=".pdf",
            size_bytes=10,
            sha256="a" * 64,
            source_uri="tg://bot/7\r\nEvil: 1",
        )
