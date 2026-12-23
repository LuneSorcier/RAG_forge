import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from functools import partial

from m02_runtime.api import RuntimeContext
from m12_extended_access.contracts import MODULE_ID
from m12_extended_access.telegram.cache import TelegramCache
from m12_extended_access.telegram.models import Retryable, TelegramTargetSpec
from m12_extended_access.telegram.protocol import (
    TelegramClientProtocol,
    TelegramEntityProtocol,
    TelegramFloodWaitError,
    TelegramMessageProtocol,
    TelegramTargetBlockedError,
)
from m12_extended_access.telegram.ranking import is_transient_status_text

MAX_FLOOD_WAIT_SECONDS: int = 120
MAX_FLOOD_RETRIES: int = 2
CANCEL_SLEEP_SLICE_SECONDS: float = 0.5
DEGRADED_TIMEOUT_THRESHOLD: int = 2
DIALOG_FETCH_LIMIT: int = 200
POLL_MESSAGE_LIMIT: int = 20
CHANNEL_ID_OFFSET: int = 1_000_000_000_000

type AsyncSleeper = Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class ExchangeTiming:
    query_reply_timeout_seconds: float = 25.0
    download_reply_timeout_seconds: float = 90.0
    poll_interval_seconds: float = 1.5
    start_pause_seconds: float = 1.0
    captcha_wait_seconds: float = 10.0
    min_target_interval_seconds: float = 8.0
    max_queries_per_run: int = 40
    chunk_timeout_seconds: float = 30.0
    total_download_timeout_seconds: float = 300.0
    sleeper: AsyncSleeper | None = None
    monotonic: Callable[[], float] | None = None


@dataclass
class ExchangeState:
    entities: dict[str, TelegramEntityProtocol]
    last_query_at: dict[str, float]
    consecutive_timeouts: dict[str, int]
    degraded_targets: set[str]
    queries_sent: int = 0
    dialogs_loaded: bool = False


def clock_now(context: RuntimeContext, timing: ExchangeTiming) -> float:
    if timing.monotonic is not None:
        return timing.monotonic()
    return context.clock.monotonic()


async def sleep_cancellable(
    context: RuntimeContext,
    timing: ExchangeTiming,
    seconds: float,
) -> None:
    if seconds <= 0.0:
        context.cancel.raise_if_cancelled()
        return
    if timing.sleeper is not None:
        context.cancel.raise_if_cancelled()
        await timing.sleeper(seconds)
        context.cancel.raise_if_cancelled()
        return
    remaining = seconds
    while remaining > 0.0:
        context.cancel.raise_if_cancelled()
        step = min(CANCEL_SLEEP_SLICE_SECONDS, remaining)
        await asyncio.sleep(step)
        remaining -= step
    context.cancel.raise_if_cancelled()


def _matches_target(entity: TelegramEntityProtocol, spec: TelegramTargetSpec) -> bool:
    if spec.kind == "group":
        return entity.is_group or not entity.is_bot
    return entity.is_bot and not entity.is_group


def _entity_matches_id(entity: TelegramEntityProtocol, wanted_id: int) -> bool:
    if entity.entity_id == wanted_id:
        return True
    if entity.is_group and entity.entity_id > 0:
        return wanted_id in {-entity.entity_id, -CHANNEL_ID_OFFSET - entity.entity_id}
    return False


def _lookup_in_dialogs(
    dialogs: Sequence[TelegramEntityProtocol],
    spec: TelegramTargetSpec,
) -> TelegramEntityProtocol | None:
    is_numeric = spec.handle.startswith("-") and spec.handle[1:].isdigit()
    wanted_id = int(spec.handle) if is_numeric else None
    for entity in dialogs:
        if wanted_id is not None and _entity_matches_id(entity, wanted_id):
            return entity
        if entity.username is not None and entity.username.lower() == spec.handle:
            return entity
    return None


async def resolve_target_entity(
    client: TelegramClientProtocol,
    spec: TelegramTargetSpec,
    state: ExchangeState,
) -> TelegramEntityProtocol:
    cached = state.entities.get(spec.handle)
    if cached is not None:
        return cached
    target_ref: str | int = (
        int(spec.handle)
        if spec.kind == "group" and spec.handle.startswith("-") and spec.handle[1:].isdigit()
        else spec.handle
    )
    entity: TelegramEntityProtocol | None = None
    try:
        entity = await client.get_entity(target_ref)
    except (ValueError, KeyError):
        if not state.dialogs_loaded:
            dialogs = await client.get_dialogs(limit=DIALOG_FETCH_LIMIT)
            state.dialogs_loaded = True
            entity = _lookup_in_dialogs(dialogs, spec)
        if entity is None:
            try:
                entity = await client.get_entity(target_ref)
            except (ValueError, KeyError) as exc:
                msg = f"Telegram target {spec.handle} could not be resolved"
                raise TelegramTargetBlockedError(msg) from exc
    if not _matches_target(entity, spec):
        msg = f"Telegram target {spec.handle} does not match configured kind {spec.kind}"
        raise TelegramTargetBlockedError(msg)
    state.entities[spec.handle] = entity
    return entity


async def call_with_flood_retry[T](
    context: RuntimeContext,
    timing: ExchangeTiming,
    target_handle: str,
    operation: Callable[[], Awaitable[T]],
) -> T:
    for attempt in range(MAX_FLOOD_RETRIES + 1):
        try:
            return await operation()
        except TelegramFloodWaitError as err:
            if err.seconds > MAX_FLOOD_WAIT_SECONDS or attempt >= MAX_FLOOD_RETRIES:
                context.logger.event(
                    MODULE_ID,
                    "WARNING",
                    "telegram_flood_wait_capped",
                    {"target": target_handle, "seconds": err.seconds},
                )
                raise Retryable(str(err)) from err
            context.logger.event(
                MODULE_ID,
                "WARNING",
                "telegram_flood_wait",
                {"target": target_handle, "seconds": err.seconds},
            )
            await sleep_cancellable(context, timing, float(err.seconds))
    msg = "Telegram flood wait retry budget exhausted"
    raise Retryable(msg)


async def enforce_rate_limit(
    context: RuntimeContext,
    spec: TelegramTargetSpec,
    state: ExchangeState,
    timing: ExchangeTiming,
) -> None:
    if state.queries_sent >= timing.max_queries_per_run:
        msg = "Telegram per-run query cap reached"
        raise Retryable(msg)
    previous = state.last_query_at.get(spec.handle)
    if previous is not None:
        elapsed = clock_now(context, timing) - previous
        remaining = timing.min_target_interval_seconds - elapsed
        if remaining > 0.0:
            await sleep_cancellable(context, timing, remaining)
    state.last_query_at[spec.handle] = clock_now(context, timing)
    state.queries_sent += 1


def _is_relevant_reply(
    msg: TelegramMessageProtocol,
    spec: TelegramTargetSpec,
    expected_reply_ids: frozenset[int],
    *,
    require_document: bool,
) -> bool:
    if msg.out or msg.is_media_non_doc:
        return False
    if spec.kind == "group" and msg.reply_to_msg_id not in expected_reply_ids:
        return False
    if require_document:
        return msg.has_document
    text = msg.raw_text.strip()
    return bool(msg.has_document or msg.buttons or (text and not is_transient_status_text(text)))


async def poll_reply(
    context: RuntimeContext,
    client: TelegramClientProtocol,
    entity: TelegramEntityProtocol,
    spec: TelegramTargetSpec,
    poll_cfg: tuple[int, frozenset[int], float, bool, int | None, ExchangeTiming],
) -> TelegramMessageProtocol | None:
    cursor_id, expected_ids, timeout_s, need_doc, watch_edit_id, timing = poll_cfg
    deadline = clock_now(context, timing) + timeout_s
    while True:
        context.cancel.raise_if_cancelled()
        messages = await call_with_flood_retry(
            context,
            timing,
            spec.handle,
            partial(
                client.get_messages,
                entity,
                min_id=cursor_id,
                limit=POLL_MESSAGE_LIMIT,
                reverse=True,
            ),
        )
        for msg in messages:
            cursor_id = max(cursor_id, msg.msg_id)
            if _is_relevant_reply(msg, spec, expected_ids, require_document=need_doc):
                return msg
        if watch_edit_id is not None and need_doc:
            edited = await call_with_flood_retry(
                context,
                timing,
                spec.handle,
                partial(client.get_message_by_id, entity, watch_edit_id),
            )
            if edited is not None and edited.has_document and not edited.is_media_non_doc:
                return edited
        if clock_now(context, timing) >= deadline:
            return None
        await sleep_cancellable(context, timing, timing.poll_interval_seconds)


def record_no_reply(
    context: RuntimeContext,
    spec: TelegramTargetSpec,
    state: ExchangeState,
    cache: TelegramCache,
) -> None:
    count = state.consecutive_timeouts.get(spec.handle, 0) + 1
    state.consecutive_timeouts[spec.handle] = count
    cache.record_target_error(spec.handle, spec.kind)
    if count >= DEGRADED_TIMEOUT_THRESHOLD:
        state.degraded_targets.add(spec.handle)
        context.logger.event(
            MODULE_ID,
            "WARNING",
            "telegram_target_degraded",
            {"target": spec.handle, "consecutive_timeouts": count},
        )
