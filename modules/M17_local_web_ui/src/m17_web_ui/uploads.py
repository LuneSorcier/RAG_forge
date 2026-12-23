import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from pathlib import Path, PureWindowsPath

import anyio
import anyio.to_thread
from fastapi import Request

from m02_runtime.api import RuntimeContext, slugify
from m15_pipeline.contracts import IMPORT_SUFFIXES, BuildSummary, ImportLocalSourceCommand
from m17_web_ui.contracts import MODULE_ID, WebImportDetails, WebUiError, WebUiSettings
from m17_web_ui.services import WebServices, run_info

UPLOADS_FOLDER: str = "uploads"
MAX_STEM_LENGTH: int = 60
STALE_UPLOAD_SECONDS: float = 21600.0
REMOVE_ATTEMPTS: int = 20
REMOVE_PAUSE_SECONDS: float = 0.1
IMPORT_FAILED_MESSAGE: str = "The file could not be imported"


def _client_leaf(filename: str) -> PureWindowsPath:
    return PureWindowsPath(PureWindowsPath(filename).name)


def _safe_name(filename: str) -> str:
    leaf = _client_leaf(filename)
    suffix = leaf.suffix.lower()
    if suffix not in IMPORT_SUFFIXES:
        raise WebUiError.unsupported_file()
    name = f"{slugify(leaf.stem, MAX_STEM_LENGTH)}{suffix}"
    return f"file-{name}" if PureWindowsPath(name).is_reserved() else name


def _remove_folder(context: RuntimeContext, folder: Path, *, raise_on_failure: bool = True) -> None:
    for _ in range(REMOVE_ATTEMPTS):
        try:
            shutil.rmtree(folder)
        except FileNotFoundError:
            return
        except OSError:
            context.clock.sleep(REMOVE_PAUSE_SECONDS)
        else:
            context.logger.event(MODULE_ID, "INFO", "upload_removed", {"folder": folder.name})
            return
    context.logger.event(MODULE_ID, "ERROR", "upload_remove_failed", {"folder": folder.name})
    if raise_on_failure:
        shown = folder.relative_to(context.paths.runtime_dir.parent).as_posix()
        raise WebUiError.upload_not_removed(shown)


def _is_stale(folder: Path, oldest_allowed: float) -> bool:
    try:
        return folder.is_dir() and folder.stat().st_mtime < oldest_allowed
    except FileNotFoundError:
        return False


def _remove_stale_uploads(context: RuntimeContext, uploads_dir: Path) -> None:
    oldest_allowed = context.clock.now_utc().timestamp() - STALE_UPLOAD_SECONDS
    for folder in uploads_dir.iterdir():
        if _is_stale(folder, oldest_allowed):
            _remove_folder(context, folder, raise_on_failure=False)


@contextmanager
def _upload_folder(context: RuntimeContext) -> Iterator[Path]:
    uploads_dir = context.paths.runtime_dir / UPLOADS_FOLDER
    uploads_dir.mkdir(parents=True, exist_ok=True)
    _remove_stale_uploads(context, uploads_dir)
    folder = Path(tempfile.mkdtemp(prefix="upload-", dir=uploads_dir))
    succeeded = False
    try:
        yield folder
        succeeded = True
    finally:
        _remove_folder(context, folder, raise_on_failure=succeeded)


async def _save_body(request: Request, target: Path, max_bytes: int) -> int:
    declared = request.headers.get("content-length", "")
    if declared.isdecimal() and int(declared) > max_bytes:
        raise WebUiError.upload_too_large(max_bytes)
    received = 0
    async with await anyio.open_file(target, "xb") as handle:
        async for block in request.stream():
            received += len(block)
            if received > max_bytes:
                raise WebUiError.upload_too_large(max_bytes)
            await handle.write(block)
    return received


def _import_command(
    topic_slug: str, details: WebImportDetails, saved_file: Path
) -> ImportLocalSourceCommand:
    identified = any((details.canonical_id, details.isbn, details.doi))
    fallback_title = None if identified else _client_leaf(details.filename).stem
    return ImportLocalSourceCommand(
        topic_slug=topic_slug,
        file_path=saved_file,
        canonical_id=details.canonical_id,
        title=details.title or fallback_title,
        authors=details.authors,
        isbn=details.isbn,
        doi=details.doi,
        source_kind=details.source_kind,
    )


def _run_import(context: RuntimeContext, command: ImportLocalSourceCommand) -> BuildSummary:
    summary = run_info(context, command, BuildSummary)
    if summary.status != "completed":
        raise WebUiError.import_failed(summary.failure_message or IMPORT_FAILED_MESSAGE)
    return summary


def _log_failure(context: RuntimeContext, topic_slug: str, error: Exception) -> None:
    context.logger.event(
        MODULE_ID,
        "WARNING",
        "upload_import_failed",
        {"topic_slug": topic_slug, "error_type": type(error).__name__, "error": str(error)},
    )


async def import_upload(
    services: WebServices, topic_slug: str, details: WebImportDetails, request: Request
) -> BuildSummary:
    context = services.context
    safe_name = _safe_name(details.filename)
    settings = context.section("web_ui", WebUiSettings)
    with services.registry.hold_import(), _upload_folder(context) as folder:
        target = folder / safe_name
        try:
            received = await _save_body(request, target, settings.max_upload_bytes)
            context.logger.event(
                MODULE_ID,
                "INFO",
                "upload_received",
                {"topic_slug": topic_slug, "byte_size": received},
            )
            command = _import_command(topic_slug, details, target)
            return await anyio.to_thread.run_sync(partial(_run_import, context, command))
        except Exception as error:
            _log_failure(context, topic_slug, error)
            raise
