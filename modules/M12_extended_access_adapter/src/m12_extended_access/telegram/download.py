import asyncio
import hashlib
import inspect
import secrets
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from m02_runtime.api import RuntimeContext
from m12_extended_access.contracts import MODULE_ID
from m12_extended_access.telegram.models import Retryable
from m12_extended_access.telegram.protocol import TelegramClientProtocol, TelegramMessageProtocol

MIN_DOCUMENT_BYTES: int = 8192
MAX_DOCUMENT_BYTES: int = 209715200
HEADER_SAMPLE_BYTES: int = 128
MOBI_OFFSET_START: int = 60
MOBI_OFFSET_END: int = 68
CHUNK_TIMEOUT_SECONDS: float = 30.0
TOTAL_DOWNLOAD_TIMEOUT_SECONDS: float = 300.0
PROGRESS_MILESTONES: tuple[int, ...] = (25, 50, 75)
ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".pdf", ".epub", ".djvu", ".mobi"})
MIME_EXTENSION_MAP: MappingProxyType[str, str] = MappingProxyType(
    {
        "application/pdf": ".pdf",
        "application/x-pdf": ".pdf",
        "application/epub+zip": ".epub",
        "image/vnd.djvu": ".djvu",
        "image/x-djvu": ".djvu",
        "application/x-mobipocket-ebook": ".mobi",
    }
)
MAGIC_PREFIXES: MappingProxyType[str, bytes] = MappingProxyType(
    {
        ".pdf": b"%PDF-",
        ".epub": b"PK\x03\x04",
        ".djvu": b"AT&TFORM",
    }
)
MOBI_MAGIC: bytes = b"BOOKMOBI"


@dataclass(frozen=True)
class DownloadedDocument:
    path: Path
    ext: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class DownloadConfig:
    chunk_timeout_seconds: float = 30.0
    total_timeout_seconds: float = 300.0
    monotonic: Callable[[], float] | None = None


def detect_document_extension(message: TelegramMessageProtocol) -> str:
    if message.file_name:
        suffix = Path(message.file_name).suffix.lower()
        if suffix in ALLOWED_EXTENSIONS:
            return suffix
        if suffix:
            msg = f"Unsupported Telegram document extension: {suffix}"
            raise Retryable(msg)
    if message.mime_type:
        cleaned_mime = message.mime_type.split(";", maxsplit=1)[0].strip().lower()
        mapped = MIME_EXTENSION_MAP.get(cleaned_mime)
        if mapped is not None:
            return mapped
    msg = "Telegram document has missing or unsupported extension"
    raise Retryable(msg)


def validate_magic_bytes(ext: str, header: bytes) -> bool:
    if ext == ".mobi":
        return (
            len(header) >= MOBI_OFFSET_END
            and header[MOBI_OFFSET_START:MOBI_OFFSET_END] == MOBI_MAGIC
        )
    expected = MAGIC_PREFIXES.get(ext)
    if expected is None:
        return False
    return header.startswith(expected)


def _check_declared_size(file_size: int | None) -> None:
    if file_size is None:
        return
    if file_size > MAX_DOCUMENT_BYTES:
        msg = "Telegram document exceeds 200 MB limit"
        raise Retryable(msg)
    if file_size < MIN_DOCUMENT_BYTES:
        msg = "Telegram document is below 8 KB floor"
        raise Retryable(msg)


def _log_progress(
    context: RuntimeContext,
    target_handle: str,
    percent: int,
    byte_size: int,
) -> None:
    context.logger.event(
        MODULE_ID,
        "INFO",
        "telegram_download_progress",
        {"target": target_handle, "percent": percent, "bytes": byte_size},
    )


async def _close_stream(stream: AsyncIterator[bytes]) -> None:
    aclose = getattr(stream, "aclose", None)
    if callable(aclose):
        res = aclose()
        if inspect.isawaitable(res):
            await res


def _file_matches_digest(path: Path, expected_size: int, expected_sha: str) -> bool:
    try:
        if not path.is_file() or path.stat().st_size != expected_size:
            return False
        hasher = hashlib.sha256()
        with path.open("rb") as handle:
            while True:
                block = handle.read(65536)
                if not block:
                    break
                hasher.update(block)
        return hasher.hexdigest() == expected_sha
    except OSError:
        return False


def _finalize_part_file(
    part_path: Path,
    incoming_dir: Path,
    ext: str,
    size_bytes: int,
    sha256: str,
) -> Path:
    final_path = incoming_dir / f"{sha256[:16]}{ext}"
    if _file_matches_digest(final_path, size_bytes, sha256):
        part_path.unlink(missing_ok=True)
        return final_path
    try:
        part_path.replace(final_path)
    except OSError as exc:
        if _file_matches_digest(final_path, size_bytes, sha256):
            part_path.unlink(missing_ok=True)
            return final_path
        msg = f"Failed to finalize downloaded file: {type(exc).__name__}"
        raise Retryable(msg) from exc
    return final_path


async def _read_next_chunk(stream: AsyncIterator[bytes], timeout_seconds: float) -> bytes | None:
    try:
        chunk = await asyncio.wait_for(anext(stream), timeout=timeout_seconds)
    except StopAsyncIteration:
        return None
    except TimeoutError as exc:
        msg = "Telegram document download stalled"
        raise Retryable(msg) from exc
    return bytes(chunk)


def _emit_progress_milestones(
    context: RuntimeContext,
    target_handle: str,
    progress_info: tuple[int, int | None],
    emitted: set[int],
) -> None:
    byte_size, expected_size = progress_info
    if not expected_size or expected_size <= 0:
        return
    pct = min(99, int((byte_size * 100) / expected_size))
    for mark in PROGRESS_MILESTONES:
        if pct >= mark and mark not in emitted:
            emitted.add(mark)
            _log_progress(context, target_handle, mark, byte_size)


async def _stream_to_part(
    context: RuntimeContext,
    stream: AsyncIterator[bytes],
    part_path: Path,
    meta: tuple[str, int | None, DownloadConfig],
) -> tuple[int, str, bytes]:
    target_handle, expected_size, cfg = meta
    clock = cfg.monotonic if cfg.monotonic is not None else context.clock.monotonic
    deadline = clock() + cfg.total_timeout_seconds
    hasher = hashlib.sha256()
    header = bytearray()
    byte_size = 0
    emitted: set[int] = set()
    with part_path.open("wb") as handle:
        while True:
            context.cancel.raise_if_cancelled()
            remaining = deadline - clock()
            if remaining <= 0.0:
                msg = "Telegram document download timed out"
                raise Retryable(msg)
            chunk = await _read_next_chunk(stream, min(cfg.chunk_timeout_seconds, remaining))
            if chunk is None:
                break
            byte_size += len(chunk)
            if byte_size > MAX_DOCUMENT_BYTES:
                msg = "Telegram document exceeded 200 MB abort cap"
                raise Retryable(msg)
            if len(header) < HEADER_SAMPLE_BYTES:
                header.extend(chunk[: HEADER_SAMPLE_BYTES - len(header)])
            handle.write(chunk)
            hasher.update(chunk)
            _emit_progress_milestones(context, target_handle, (byte_size, expected_size), emitted)
    return (byte_size, hasher.hexdigest(), bytes(header))


def _validate_downloaded_payload(ext: str, byte_size: int, header: bytes) -> None:
    if byte_size < MIN_DOCUMENT_BYTES:
        msg = "Downloaded Telegram document is below 8 KB floor"
        raise Retryable(msg)
    if not validate_magic_bytes(ext, header):
        msg = f"Telegram document failed magic-byte check for {ext}"
        raise Retryable(msg)


async def _stream_or_retryable(
    context: RuntimeContext,
    stream: AsyncIterator[bytes],
    part_path: Path,
    meta: tuple[str, int | None, DownloadConfig],
) -> tuple[int, str, bytes]:
    try:
        return await _stream_to_part(context, stream, part_path, meta)
    except OSError as exc:
        msg = f"Telegram document download failed: {type(exc).__name__}"
        raise Retryable(msg) from exc


async def download_message_document(
    context: RuntimeContext,
    client: TelegramClientProtocol,
    message: TelegramMessageProtocol,
    target_handle: str,
    config: DownloadConfig | None = None,
) -> DownloadedDocument:
    ext = detect_document_extension(message)
    _check_declared_size(message.file_size)
    cfg = config or DownloadConfig()
    incoming_dir = context.paths.repo_root.resolve() / "var" / "incoming"
    incoming_dir.mkdir(parents=True, exist_ok=True)
    part_path = incoming_dir / f"{secrets.token_hex(8)}.part"
    stream = client.iter_download(message)
    completed = False
    try:
        byte_size, sha256, header = await _stream_or_retryable(
            context, stream, part_path, (target_handle, message.file_size, cfg)
        )
        _validate_downloaded_payload(ext, byte_size, header)
        final_path = _finalize_part_file(part_path, incoming_dir, ext, byte_size, sha256)
        completed = True
        _log_progress(context, target_handle, 100, byte_size)
        return DownloadedDocument(path=final_path, ext=ext, size_bytes=byte_size, sha256=sha256)
    finally:
        try:
            await _close_stream(stream)
        finally:
            if not completed:
                part_path.unlink(missing_ok=True)
