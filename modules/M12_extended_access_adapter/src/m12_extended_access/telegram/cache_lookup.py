import hashlib
import time
from pathlib import Path

from m02_runtime.api import RuntimeContext
from m11_staging_guard.contracts import ExtendedFetchResult, LocalFileSpec
from m12_extended_access.contracts import MODULE_ID
from m12_extended_access.telegram.cache import CachedDownload, TelegramCache
from m12_extended_access.telegram.download import DownloadedDocument
from m12_extended_access.telegram.models import TelegramSettings, TelegramSourceError
from m12_extended_access.telegram.protocol import (
    TelegramAuthError,
    TelegramClientFactory,
    TelegramClientProtocol,
)
from m12_extended_access.telegram.ranking import QueryCandidate


def settings_ready(settings: TelegramSettings) -> bool:
    if not settings.enabled or settings.credentials is None or settings.session is None:
        return False
    return any(target.enabled for target in settings.targets)


async def _safe_disconnect(client: TelegramClientProtocol) -> None:
    try:
        await client.disconnect()
    except (TelegramSourceError, OSError, TimeoutError, RuntimeError):
        return


async def _ensure_authorized(client: TelegramClientProtocol) -> None:
    await client.connect()
    if not await client.is_user_authorized():
        msg = "Telegram session is not authorized"
        raise TelegramAuthError(msg)


async def connect_authorized_client(
    factory: TelegramClientFactory,
    settings: TelegramSettings,
) -> TelegramClientProtocol:
    client = factory(settings)
    try:
        await _ensure_authorized(client)
    except BaseException:
        await _safe_disconnect(client)
        raise
    return client


def authoritative_cache_candidates(
    candidates: tuple[QueryCandidate, ...],
) -> tuple[QueryCandidate, ...]:
    strong = tuple(item for item in candidates if item.kind in {"doi", "isbn"})
    return strong if strong else candidates


def _compute_file_sha256(path: Path) -> str | None:
    try:
        hasher = hashlib.sha256()
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(65536)
                if not chunk:
                    break
                hasher.update(chunk)
    except OSError:
        return None
    return hasher.hexdigest()


def verify_cached_file(repo_root: Path, record: CachedDownload) -> Path | None:
    incoming_root = (repo_root.resolve() / "var" / "incoming").resolve()
    try:
        resolved = Path(record.file_path).resolve(strict=True)
        size_ok = (
            resolved.is_relative_to(incoming_root)
            and resolved.is_file()
            and resolved.stat().st_size == record.size_bytes
        )
    except OSError:
        return None
    if not size_ok:
        return None
    return resolved if _compute_file_sha256(resolved) == record.sha256 else None


def lookup_cached_result(
    context: RuntimeContext,
    cache: TelegramCache,
    candidates: tuple[QueryCandidate, ...],
) -> ExtendedFetchResult | None:
    for candidate in authoritative_cache_candidates(candidates):
        cached = cache.get_download(candidate.cache_key)
        if cached is None:
            continue
        verified = verify_cached_file(context.paths.repo_root, cached)
        if verified is None:
            cache.delete_download(candidate.cache_key)
            continue
        context.logger.event(
            MODULE_ID,
            "INFO",
            "telegram_cache_hit",
            {"identifier_kind": candidate.kind, "size_bytes": cached.size_bytes},
        )
        spec = LocalFileSpec(
            path=verified,
            ext=cached.ext,
            size_bytes=cached.size_bytes,
            sha256=cached.sha256,
            source_uri=f"tg://cache/{cached.sha256[:16]}{cached.ext}",
        )
        return ExtendedFetchResult(
            status="local_file", local_file=spec, detail="Telegram cache hit"
        )
    return None


def store_cache_entries(
    cache: TelegramCache,
    candidates: tuple[QueryCandidate, ...],
    matched_key: str,
    doc: DownloadedDocument,
) -> None:
    auth_keys = tuple(item.cache_key for item in authoritative_cache_candidates(candidates))
    keys = auth_keys if matched_key in auth_keys else (*auth_keys, matched_key)
    now_ts = int(time.time())
    for key in dict.fromkeys(keys):
        cache.put_download(
            CachedDownload(
                normalized_identifier=key,
                sha256=doc.sha256,
                file_path=str(doc.path),
                ext=doc.ext,
                size_bytes=doc.size_bytes,
                cached_at=now_ts,
            )
        )
