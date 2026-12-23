import asyncio
import sqlite3
from collections.abc import Awaitable
from contextlib import ExitStack
from dataclasses import replace
from typing import Literal, override

from pydantic import ValidationError

from m02_runtime.api import RuntimeContext
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    ExtendedAccessPort,
    ExtendedFetchResult,
    LocalFileSpec,
)
from m12_extended_access.contracts import MODULE_ID
from m12_extended_access.telegram.cache import TelegramCache
from m12_extended_access.telegram.cache_lookup import (
    connect_authorized_client,
    lookup_cached_result,
    settings_ready,
    store_cache_entries,
)
from m12_extended_access.telegram.client import create_telethon_client
from m12_extended_access.telegram.exchange import (
    AsyncSleeper,
    ExchangeContext,
    ExchangeState,
    query_target_once,
)
from m12_extended_access.telegram.exchange import ExchangeTiming as TelegramAdapterTiming
from m12_extended_access.telegram.lock import TelegramSessionLock
from m12_extended_access.telegram.models import (
    Challenge,
    Miss,
    TelegramSettings,
    TelegramSourceError,
    TelegramTargetSpec,
)
from m12_extended_access.telegram.protocol import (
    TelegramAuthError,
    TelegramClientFactory,
    TelegramClientProtocol,
    TelegramTargetBlockedError,
)
from m12_extended_access.telegram.ranking import QueryCandidate, build_query_candidates
from m12_extended_access.telegram.store import load_settings

__all__ = ("TelegramAdapterTiming", "TelegramDocsAdapter")


def _recoverable_errors() -> tuple[type[BaseException], ...]:
    return (
        TelegramSourceError,
        OSError,
        TimeoutError,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
        sqlite3.Error,
        ValidationError,
    )


class TelegramDocsAdapter(ExtendedAccessPort):
    name: str = "telegram_docs"

    def __init__(
        self,
        context: RuntimeContext,
        *,
        client_factory: TelegramClientFactory | None = None,
        timing: TelegramAdapterTiming | None = None,
        sleeper: AsyncSleeper | None = None,
    ) -> None:
        self._context = context
        self._client_factory: TelegramClientFactory = client_factory or create_telethon_client
        base = timing or TelegramAdapterTiming()
        self._timing = base if sleeper is None else replace(base, sleeper=sleeper)
        self._cache = TelegramCache(context.paths.repo_root)
        self._lock = TelegramSessionLock(context.paths.repo_root)
        self._lock_stack: ExitStack | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: TelegramClientProtocol | None = None
        self._state = ExchangeState({}, {}, {}, set())
        self._auth_failed = False

    def _run_coro[T](self, coro: Awaitable[T]) -> T:
        if self._loop is None:
            self._loop = asyncio.new_event_loop()
        return self._loop.run_until_complete(coro)

    def _ensure_client(self, settings: TelegramSettings) -> TelegramClientProtocol:
        if self._client is not None:
            return self._client
        stack = ExitStack()
        try:
            stack.enter_context(self._lock.acquire())
            self._lock_stack = stack
            client = self._run_coro(connect_authorized_client(self._client_factory, settings))
        except BaseException:
            self.close()
            raise
        else:
            self._client = client
            return client

    def close(self) -> None:
        client = self._client
        self._client = None
        loop = self._loop
        self._loop = None
        try:
            if client is not None and loop is not None and not loop.is_closed():
                loop.run_until_complete(client.disconnect())
        except _recoverable_errors():
            pass
        finally:
            if loop is not None and not loop.is_closed():
                loop.close()
            stack = self._lock_stack
            self._lock_stack = None
            if stack is not None:
                stack.close()

    def _try_target(
        self,
        client: TelegramClientProtocol,
        spec: TelegramTargetSpec,
        target: AcquisitionTarget,
        all_candidates: tuple[QueryCandidate, ...],
    ) -> ExtendedFetchResult | None:
        allowed_kinds = {item.kind for item in all_candidates}
        effective_ids = tuple(kind for kind in spec.supported_identifiers if kind in allowed_kinds)
        queries = build_query_candidates(target, effective_ids)
        ex_ctx = ExchangeContext(self._context, client, self._cache, self._state, self._timing)
        for query in queries:
            try:
                doc, msg_id = self._run_coro(query_target_once(ex_ctx, spec, query, target))
            except Miss:
                continue
            store_cache_entries(self._cache, all_candidates, query.cache_key, doc)
            file_spec = LocalFileSpec(
                path=doc.path,
                ext=doc.ext,
                size_bytes=doc.size_bytes,
                sha256=doc.sha256,
                source_uri=f"tg://{spec.handle}/{msg_id}",
            )
            return ExtendedFetchResult(
                status="local_file",
                local_file=file_spec,
                detail=f"Telegram document fetched from {spec.handle}",
            )
        return None

    def _log_failover(self, handle: str, reason: str, *, warn: bool = True) -> None:
        level: Literal["INFO", "WARNING"] = "WARNING" if warn else "INFO"
        self._context.logger.event(
            MODULE_ID, level, "telegram_target_failover", {"target": handle, "reason": reason}
        )

    def _probe_single_target(
        self,
        client: TelegramClientProtocol,
        spec: TelegramTargetSpec,
        target: AcquisitionTarget,
        candidates: tuple[QueryCandidate, ...],
    ) -> tuple[ExtendedFetchResult | None, bool]:
        try:
            hit = self._try_target(client, spec, target, candidates)
        except Challenge as err:
            self._state.degraded_targets.add(spec.handle)
            payload = {"target": spec.handle, "detail": str(err)}
            self._context.logger.event(MODULE_ID, "WARNING", "telegram_challenge", payload)
            return (None, True)
        except TelegramAuthError:
            raise
        except TelegramTargetBlockedError as err:
            self._state.degraded_targets.add(spec.handle)
            self._log_failover(spec.handle, str(err))
            return (None, False)
        except _recoverable_errors() as err:
            self._log_failover(spec.handle, str(err))
            return (None, False)
        if hit is None:
            self._log_failover(spec.handle, "miss", warn=False)
        return (hit, False)

    def _open_client_or_error(
        self,
        settings: TelegramSettings,
    ) -> tuple[TelegramClientProtocol | None, ExtendedFetchResult | None]:
        try:
            return (self._ensure_client(settings), None)
        except TelegramAuthError as err:
            self._auth_failed = True
            self._context.logger.event(
                MODULE_ID, "ERROR", "telegram_auth_failed", {"detail": str(err)}
            )
            return (None, ExtendedFetchResult(status="unavailable", detail=str(err)))
        except _recoverable_errors() as err:
            self._context.logger.event(MODULE_ID, "WARNING", "telegram_error", {"detail": str(err)})
            return (None, ExtendedFetchResult(status="unavailable", detail=str(err)))

    def _search_targets(
        self,
        settings: TelegramSettings,
        target: AcquisitionTarget,
        candidates: tuple[QueryCandidate, ...],
    ) -> ExtendedFetchResult:
        client, open_err = self._open_client_or_error(settings)
        if open_err is not None or client is None:
            return open_err or ExtendedFetchResult(status="unavailable", detail="Client error")
        saw_challenge = False
        for spec in settings.targets:
            if not spec.enabled or spec.handle in self._state.degraded_targets:
                continue
            try:
                hit, challenged = self._probe_single_target(client, spec, target, candidates)
            except TelegramAuthError as err:
                self._auth_failed = True
                self.close()
                self._context.logger.event(
                    MODULE_ID, "ERROR", "telegram_auth_failed", {"detail": str(err)}
                )
                return ExtendedFetchResult(status="unavailable", detail=str(err))
            if hit is not None:
                return hit
            saw_challenge = saw_challenge or challenged
        return ExtendedFetchResult(
            status="handoff_deferred" if saw_challenge else "unavailable",
            detail=(
                "Telegram captcha challenge"
                if saw_challenge
                else "No Telegram target returned file"
            ),
        )

    def _load_ready_settings(self) -> tuple[TelegramSettings | None, ExtendedFetchResult | None]:
        try:
            settings = load_settings(self._context.paths.repo_root, context=self._context)
        except TelegramSourceError as err:
            self._context.logger.event(MODULE_ID, "WARNING", "telegram_error", {"detail": str(err)})
            return (None, ExtendedFetchResult(status="unavailable", detail=str(err)))
        if not settings_ready(settings):
            res = ExtendedFetchResult(status="skipped_unconfigured", detail="Telegram unconfigured")
            return (None, res)
        if self._auth_failed:
            res = ExtendedFetchResult(status="unavailable", detail="Telegram auth failed earlier")
            return (None, res)
        return (settings, None)

    @override
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        self._context.cancel.raise_if_cancelled()
        settings, early = self._load_ready_settings()
        if early is not None or settings is None:
            return early or ExtendedFetchResult(
                status="skipped_unconfigured", detail="Unconfigured"
            )
        candidates = build_query_candidates(target, settings.supported_identifiers)
        if not candidates:
            return ExtendedFetchResult(status="unavailable", detail="No queryable source metadata")
        cached = lookup_cached_result(self._context, self._cache, candidates)
        if cached is not None:
            return cached
        self._context.logger.event(
            MODULE_ID, "INFO", "telegram_cache_miss", {"canonical_id": str(target.canonical_id)}
        )
        return self._search_targets(settings, target, candidates)
