import secrets
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from m02_runtime.api import RuntimeContext
from m11_staging_guard.contracts import MODULE_ID, StagingDeleteFailed

DELETE_POLL_INTERVAL_SECONDS: float = 0.05
SAFE_STAGED_SUFFIXES: frozenset[str] = frozenset(
    {".pdf", ".epub", ".html", ".htm", ".xhtml", ".md", ".txt"}
)
DEFAULT_STAGED_SUFFIX: str = ".bin"


def allocate_staged_path(staging_dir: Path, resolved_url: str) -> Path:
    staging_dir.mkdir(parents=True, exist_ok=True)
    raw_suffix = PurePosixPath(urlsplit(resolved_url).path).suffix.lower()
    suffix = raw_suffix if raw_suffix in SAFE_STAGED_SUFFIXES else DEFAULT_STAGED_SUFFIX
    return staging_dir / f"staged-{secrets.token_hex(8)}{suffix}"


def delete_file_with_retry(
    file_path: Path,
    retry_seconds: float,
    context: RuntimeContext,
) -> None:
    deadline = context.clock.monotonic() + retry_seconds
    while True:
        try:
            file_path.unlink(missing_ok=True)
        except OSError:
            if not file_path.exists():
                return
            remaining = deadline - context.clock.monotonic()
            if remaining <= 0.0:
                context.logger.event(
                    MODULE_ID,
                    "ERROR",
                    "staging_delete_failed",
                    {"path": str(file_path)},
                )
                raise StagingDeleteFailed(file_path) from None
            context.clock.sleep(min(DELETE_POLL_INTERVAL_SECONDS, remaining))
        else:
            if not file_path.exists():
                return


def sweep_staging_dir(
    staging_dir: Path,
    retry_seconds: float,
    context: RuntimeContext,
) -> int:
    staging_dir.mkdir(parents=True, exist_ok=True)
    files_to_remove = sorted(
        (item for item in staging_dir.rglob("*") if item.is_file()),
        key=lambda item: item.as_posix(),
    )
    removed_count = 0
    for leftover_file in files_to_remove:
        delete_file_with_retry(leftover_file, retry_seconds, context)
        removed_count += 1
    dirs_to_remove = sorted(
        (item for item in staging_dir.rglob("*") if item.is_dir()),
        key=lambda item: len(item.parts),
        reverse=True,
    )
    for leftover_dir in dirs_to_remove:
        leftover_dir.rmdir()
    context.logger.event(
        MODULE_ID,
        "INFO",
        "staging_sweep_completed",
        {"removed_count": removed_count},
    )
    return removed_count
