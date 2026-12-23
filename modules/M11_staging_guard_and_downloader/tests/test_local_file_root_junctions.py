import hashlib
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest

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
    StagingSettings,
)


def _payload() -> bytes:
    return b"%PDF-1.7\njunction boundary test\n%%EOF\n"


class _StaticPort(ExtendedAccessPort):
    def __init__(self, spec: LocalFileSpec) -> None:
        self._spec = spec

    @override
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        assert target.canonical_id
        return ExtendedFetchResult(status="local_file", local_file=self._spec, detail="j")


@pytest.fixture
def junction_ctx(tmp_path: Path) -> Iterator[RuntimeContext]:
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


def _make_junction(link_path: Path, target_dir: Path) -> bool:
    try:
        link_path.symlink_to(target_dir, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            return False
        comspec = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
        proc = subprocess.run(
            [comspec, "/c", "mklink", "/J", str(link_path), str(target_dir)],
            capture_output=True,
            check=False,
        )
        return proc.returncode == 0
    return True


def _stage_and_assert_failed(context: RuntimeContext, path: Path) -> None:
    data = _payload()
    spec = LocalFileSpec(
        path=path,
        ext=".pdf",
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        source_uri="tg://bot/99",
    )
    limits = DownloadLimits(max_bytes=4096, timeout_seconds=2.0, max_attempts=2)
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0 (test)")
    target = AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/junc"),
        source_kind="academic_paper",
        title="Junction Test",
    )
    with (
        open_staging_guard(context, limits, policy, _StaticPort(spec)) as guard,
        guard.acquire(target) as outcome,
    ):
        assert outcome.status == "failed"
        assert outcome.artifact is None


def test_rejects_incoming_dir_junction_and_external_link_to_incoming(
    junction_ctx: RuntimeContext, tmp_path: Path
) -> None:
    outside = tmp_path / "external_secret_dir"
    outside.mkdir()
    outside_file = outside / "leak.pdf"
    outside_file.write_bytes(_payload())

    var_dir = junction_ctx.paths.repo_root / "var"
    var_dir.mkdir(parents=True, exist_ok=True)
    incoming_link = var_dir / "incoming"
    assert _make_junction(incoming_link, outside)
    _stage_and_assert_failed(junction_ctx, incoming_link / "leak.pdf")

    incoming_link.rmdir()
    real_incoming = var_dir / "incoming"
    real_incoming.mkdir()
    real_file = real_incoming / "real.pdf"
    real_file.write_bytes(_payload())
    ext_alias = tmp_path / "alias_to_incoming"
    assert _make_junction(ext_alias, real_incoming)
    _stage_and_assert_failed(junction_ctx, ext_alias / "real.pdf")
