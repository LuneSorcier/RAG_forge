from dataclasses import dataclass

from m02_runtime.api import RuntimeContext
from m11_staging_guard.contracts import AcquisitionTarget
from m12_extended_access.contracts import MODULE_ID
from m12_extended_access.telegram.cache import TelegramCache
from m12_extended_access.telegram.download import (
    DownloadConfig,
    DownloadedDocument,
    download_message_document,
)
from m12_extended_access.telegram.models import (
    Challenge,
    Miss,
    Retryable,
    TelegramTargetSpec,
)
from m12_extended_access.telegram.polling import (
    AsyncSleeper,
    ExchangeState,
    ExchangeTiming,
    call_with_flood_retry,
    enforce_rate_limit,
    poll_reply,
    record_no_reply,
    resolve_target_entity,
    sleep_cancellable,
)
from m12_extended_access.telegram.protocol import (
    TelegramClientProtocol,
    TelegramEntityProtocol,
    TelegramMessageProtocol,
)
from m12_extended_access.telegram.ranking import (
    QueryCandidate,
    is_captcha_text,
    is_not_found_text,
    parse_numbered_options,
    select_best_inline_button,
)

__all__ = (
    "AsyncSleeper",
    "ExchangeContext",
    "ExchangeState",
    "ExchangeTiming",
    "query_target_once",
)


@dataclass(frozen=True)
class ExchangeContext:
    runtime: RuntimeContext
    client: TelegramClientProtocol
    cache: TelegramCache
    state: ExchangeState
    timing: ExchangeTiming


async def _ensure_bot_started(
    ctx: ExchangeContext,
    spec: TelegramTargetSpec,
    entity: TelegramEntityProtocol,
) -> None:
    if spec.kind != "bot" or not entity.is_bot or entity.is_group:
        return
    existing = ctx.cache.get_target_state(spec.handle)
    if existing is not None and existing.started_at is not None:
        return
    await call_with_flood_retry(
        ctx.runtime, ctx.timing, spec.handle, lambda: ctx.client.send_message(entity, "/start")
    )
    ctx.cache.record_target_started(spec.handle, "bot")
    await sleep_cancellable(ctx.runtime, ctx.timing, ctx.timing.start_pause_seconds)


async def _send_query_and_wait(
    ctx: ExchangeContext,
    spec: TelegramTargetSpec,
    entity: TelegramEntityProtocol,
    candidate: QueryCandidate,
) -> tuple[TelegramMessageProtocol, TelegramMessageProtocol]:
    await enforce_rate_limit(ctx.runtime, spec, ctx.state, ctx.timing)
    sent = await call_with_flood_retry(
        ctx.runtime,
        ctx.timing,
        spec.handle,
        lambda: ctx.client.send_message(entity, candidate.query_text),
    )
    ctx.runtime.logger.event(
        MODULE_ID,
        "INFO",
        "telegram_query_sent",
        {"target": spec.handle, "identifier_kind": candidate.kind},
    )
    poll_cfg = (
        sent.msg_id,
        frozenset({sent.msg_id}),
        ctx.timing.query_reply_timeout_seconds,
        False,
        None,
        ctx.timing,
    )
    reply = await poll_reply(ctx.runtime, ctx.client, entity, spec, poll_cfg)
    if reply is None:
        record_no_reply(ctx.runtime, spec, ctx.state, ctx.cache)
        msg = f"No reply from Telegram target {spec.handle}"
        raise Retryable(msg)
    ctx.state.consecutive_timeouts[spec.handle] = 0
    return (sent, reply)


async def _await_selected_document(
    ctx: ExchangeContext,
    spec: TelegramTargetSpec,
    entity: TelegramEntityProtocol,
    wait_args: tuple[int, frozenset[int], int | None],
) -> TelegramMessageProtocol:
    cursor_id, expected_ids, watch_edit_id = wait_args
    poll_cfg = (
        cursor_id,
        expected_ids,
        ctx.timing.download_reply_timeout_seconds,
        True,
        watch_edit_id,
        ctx.timing,
    )
    doc_msg = await poll_reply(ctx.runtime, ctx.client, entity, spec, poll_cfg)
    if doc_msg is None:
        record_no_reply(ctx.runtime, spec, ctx.state, ctx.cache)
        msg = f"Timed out waiting for document from {spec.handle}"
        raise Retryable(msg)
    ctx.state.consecutive_timeouts[spec.handle] = 0
    return doc_msg


async def _select_from_reply(
    ctx: ExchangeContext,
    spec: TelegramTargetSpec,
    entity: TelegramEntityProtocol,
    pair: tuple[TelegramMessageProtocol, TelegramMessageProtocol, AcquisitionTarget],
) -> TelegramMessageProtocol:
    sent, reply, target = pair
    button = select_best_inline_button(reply, target.publication_year)
    if button is not None:
        alert = await call_with_flood_retry(ctx.runtime, ctx.timing, spec.handle, button.click)
        if alert and is_captcha_text(alert):
            raise Challenge(alert)
        if alert and is_not_found_text(alert):
            raise Miss(alert)
        expected = frozenset({sent.msg_id, reply.msg_id})
        return await _await_selected_document(
            ctx, spec, entity, (reply.msg_id, expected, reply.msg_id)
        )
    options = parse_numbered_options(reply.raw_text, target.publication_year)
    if not options:
        msg = f"No selectable results returned by {spec.handle}"
        raise Miss(msg)
    choice_msg = await call_with_flood_retry(
        ctx.runtime,
        ctx.timing,
        spec.handle,
        lambda: ctx.client.send_message(entity, options[0].choice, reply_to=reply.msg_id),
    )
    cursor_id = max(reply.msg_id, choice_msg.msg_id)
    expected = frozenset({sent.msg_id, reply.msg_id, choice_msg.msg_id})
    return await _await_selected_document(ctx, spec, entity, (cursor_id, expected, None))


async def query_target_once(
    ctx: ExchangeContext,
    spec: TelegramTargetSpec,
    candidate: QueryCandidate,
    target: AcquisitionTarget,
) -> tuple[DownloadedDocument, int]:
    entity = await resolve_target_entity(ctx.client, spec, ctx.state)
    await _ensure_bot_started(ctx, spec, entity)
    sent, reply = await _send_query_and_wait(ctx, spec, entity, candidate)
    if not reply.has_document and is_captcha_text(reply.raw_text):
        await sleep_cancellable(ctx.runtime, ctx.timing, ctx.timing.captcha_wait_seconds)
        sent, reply = await _send_query_and_wait(ctx, spec, entity, candidate)
        if not reply.has_document and is_captcha_text(reply.raw_text):
            msg = f"Telegram target {spec.handle} requested captcha verification"
            raise Challenge(msg)
    if not reply.has_document and is_not_found_text(reply.raw_text):
        msg = f"Telegram target {spec.handle} reported not found"
        raise Miss(msg)
    doc_msg = (
        reply
        if reply.has_document
        else await _select_from_reply(ctx, spec, entity, (sent, reply, target))
    )
    dl_cfg = DownloadConfig(
        chunk_timeout_seconds=ctx.timing.chunk_timeout_seconds,
        total_timeout_seconds=ctx.timing.total_download_timeout_seconds,
        monotonic=ctx.timing.monotonic,
    )
    downloaded = await download_message_document(
        ctx.runtime, ctx.client, doc_msg, spec.handle, dl_cfg
    )
    return (downloaded, doc_msg.msg_id)
