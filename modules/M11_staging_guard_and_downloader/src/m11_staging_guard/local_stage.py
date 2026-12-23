import hashlib
import os
import stat
from pathlib import Path
from typing import BinaryIO

from m11_staging_guard.cleanup import allocate_staged_path, delete_file_with_retry
from m11_staging_guard.contracts import LocalFileSpec
from m11_staging_guard.stream import AttemptStatus, DownloadAttemptResult, DownloadContext

COPY_CHUNK_BYTES: int = 65536
INCOMING_PARTS: tuple[str, str] = ("var", "incoming")


def _failed(reason: str, status: AttemptStatus = "failed") -> DownloadAttemptResult:
    return DownloadAttemptResult(status=status, failure_reason=reason, retryable=False)


def _is_link_or_junction(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _resolve_ancestor(path: Path) -> Path | None:
    try:
        return path.resolve(strict=True)
    except OSError:
        return None


def _has_unsafe_link_chain(candidate: Path, incoming_root: Path) -> bool:
    unsafe = _is_link_or_junction(candidate)
    current = candidate.parent
    while not unsafe:
        if _is_link_or_junction(current):
            unsafe = True
            break
        resolved_current = _resolve_ancestor(current)
        if resolved_current == incoming_root:
            break
        if (
            resolved_current is None
            or not resolved_current.is_relative_to(incoming_root)
            or current.parent == current
        ):
            unsafe = True
            break
        current = current.parent
    return unsafe


def _check_lstat_mode(mode: int, candidate: Path) -> str | None:
    if stat.S_ISLNK(mode) or _is_link_or_junction(candidate):
        return "Local file must not be a symbolic link or junction"
    if stat.S_ISDIR(mode):
        return "Local file path points to a directory"
    if not stat.S_ISREG(mode):
        return "Local file path must be a regular file"
    return None


def _check_lstat(candidate: Path) -> str | None:
    try:
        lstat_info = candidate.lstat()
    except FileNotFoundError:
        return "Local file does not exist"
    except OSError:
        return "Local file could not be inspected"
    return _check_lstat_mode(lstat_info.st_mode, candidate)


def _check_resolved_confinement(candidate: Path, incoming_root: Path) -> Path | str:
    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        return "Local file could not be resolved"
    if resolved == incoming_root or not resolved.is_relative_to(incoming_root):
        return "Local file must reside inside var/incoming"
    if _has_unsafe_link_chain(candidate, incoming_root):
        return "Local file ancestor directory contains a symbolic link or junction"
    return resolved


def _resolve_trusted_incoming_root(repo_root: Path) -> Path | str:
    resolved_repo = _resolve_ancestor(repo_root)
    if resolved_repo is None:
        return "Workspace root could not be resolved"
    var_dir = resolved_repo / INCOMING_PARTS[0]
    incoming_dir = var_dir / INCOMING_PARTS[1]
    if _is_link_or_junction(var_dir) or _is_link_or_junction(incoming_dir):
        return "Incoming storage directory must not be a symbolic link or junction"
    resolved_incoming = _resolve_ancestor(incoming_dir)
    if resolved_incoming is None or not resolved_incoming.is_relative_to(resolved_repo):
        return "Incoming storage directory is invalid or outside workspace"
    return resolved_incoming


def _resolve_incoming_source(local_file: LocalFileSpec, repo_root: Path) -> Path | str:
    candidate = local_file.path
    error: str | None = None
    if not candidate.is_absolute():
        error = "Local file path must be absolute"
    elif ".." in candidate.parts:
        error = "Local file path must not contain parent traversal segments"
    else:
        error = _check_lstat(candidate)
    if error is not None:
        return error
    incoming_root = _resolve_trusted_incoming_root(repo_root)
    if isinstance(incoming_root, str):
        return incoming_root
    return _check_resolved_confinement(candidate, incoming_root)


def _copy_and_hash(
    src_handle: BinaryIO,
    staged_path: Path,
    download_ctx: DownloadContext,
) -> tuple[AttemptStatus, int, str, str | None]:
    hasher = hashlib.sha256()
    byte_size = 0
    max_bytes = download_ctx.limits.max_bytes
    with staged_path.open("wb") as dst_handle:
        while True:
            download_ctx.runtime.cancel.raise_if_cancelled()
            chunk = src_handle.read(COPY_CHUNK_BYTES)
            if not chunk:
                return ("staged", byte_size, hasher.hexdigest(), None)
            byte_size += len(chunk)
            if byte_size > max_bytes:
                reason = f"Local file exceeded limit of {max_bytes} bytes"
                return ("exceeded_byte_limit", byte_size, "", reason)
            dst_handle.write(chunk)
            hasher.update(chunk)


def _check_opened_stat(src_handle: BinaryIO, max_bytes: int) -> DownloadAttemptResult | None:
    file_stat = os.fstat(src_handle.fileno())
    if not stat.S_ISREG(file_stat.st_mode):
        return _failed("Local file path must be a regular file")
    if file_stat.st_size > max_bytes:
        return _failed(f"Local file exceeded limit of {max_bytes} bytes", "exceeded_byte_limit")
    if file_stat.st_size < 1:
        return _failed("Local file is empty")
    return None


def _verify_copy(
    local_file: LocalFileSpec,
    copy_result: tuple[AttemptStatus, int, str, str | None],
) -> DownloadAttemptResult | None:
    status, byte_size, sha256_hex, reason = copy_result
    if status != "staged":
        return _failed(reason or "Local file copy failed", status)
    if byte_size != local_file.size_bytes:
        return _failed(
            f"Local file size mismatch: expected {local_file.size_bytes}, got {byte_size}"
        )
    if sha256_hex != local_file.sha256:
        return _failed("Local file SHA-256 digest mismatch")
    return None


def _stage_opened_file(
    src_handle: BinaryIO,
    local_file: LocalFileSpec,
    download_ctx: DownloadContext,
) -> DownloadAttemptResult:
    stat_failure = _check_opened_stat(src_handle, download_ctx.limits.max_bytes)
    if stat_failure is not None:
        return stat_failure
    staged_path = allocate_staged_path(
        download_ctx.runtime.paths.staging_dir,
        f"local:///artifact{local_file.ext}",
    )
    keep_file = False
    try:
        copy_result = _copy_and_hash(src_handle, staged_path, download_ctx)
        failure = _verify_copy(local_file, copy_result)
        if failure is not None:
            return failure
        _, byte_size, sha256_hex, _ = copy_result
        keep_file = True
        return DownloadAttemptResult(
            status="staged",
            resolved_url=local_file.source_uri,
            path=staged_path,
            byte_size=byte_size,
            sha256_hex=sha256_hex,
            content_type_header=None,
            retryable=False,
        )
    finally:
        if not keep_file:
            delete_file_with_retry(
                staged_path,
                download_ctx.delete_retry_seconds,
                download_ctx.runtime,
            )


def stage_local_file(
    local_file: LocalFileSpec,
    download_ctx: DownloadContext,
) -> DownloadAttemptResult:
    download_ctx.runtime.cancel.raise_if_cancelled()
    max_bytes = download_ctx.limits.max_bytes
    if local_file.size_bytes > max_bytes:
        return _failed(f"Local file exceeded limit of {max_bytes} bytes", "exceeded_byte_limit")
    resolved = _resolve_incoming_source(local_file, download_ctx.runtime.paths.repo_root)
    if isinstance(resolved, str):
        return _failed(resolved)
    try:
        with resolved.open("rb") as src_handle:
            return _stage_opened_file(src_handle, local_file, download_ctx)
    except OSError:
        return _failed("Local file could not be read")
