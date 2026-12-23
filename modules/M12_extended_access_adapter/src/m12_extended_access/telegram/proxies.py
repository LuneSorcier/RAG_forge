import inspect
from collections.abc import Sequence
from dataclasses import dataclass

from telethon.errors import (
    ApiIdInvalidError,
    AuthKeyError,
    AuthKeyInvalidError,
    AuthKeyPermEmptyError,
    AuthKeyUnregisteredError,
    ChannelPrivateError,
    ChatWriteForbiddenError,
    FloodError,
    FloodPremiumWaitError,
    FloodWaitError,
    InputUserDeactivatedError,
    InvalidBufferError,
    InvalidChecksumError,
    RPCError,
    SecurityError,
    SessionExpiredError,
    SessionRevokedError,
    SlowModeWaitError,
    UnauthorizedError,
    UserDeactivatedBanError,
    UserDeactivatedError,
    UserIsBlockedError,
    UsernameInvalidError,
    UsernameNotOccupiedError,
)

from m12_extended_access.telegram.models import Retryable, TelegramSourceError
from m12_extended_access.telegram.protocol import (
    TelegramAuthError,
    TelegramButtonProtocol,
    TelegramFloodWaitError,
    TelegramTargetBlockedError,
)

NON_DOC_MEDIA_ATTRS: tuple[str, ...] = ("sticker", "gif", "video", "audio", "voice", "video_note")
CHANNEL_ID_OFFSET: int = 1_000_000_000_000


def telethon_rpc_errors() -> tuple[type[BaseException], ...]:
    return (
        RPCError,
        SecurityError,
        InvalidBufferError,
        InvalidChecksumError,
        AuthKeyError,
        OSError,
        TimeoutError,
    )


def translate_telethon_error(exc: BaseException) -> TelegramSourceError:
    if isinstance(
        exc,
        (
            ApiIdInvalidError,
            UnauthorizedError,
            AuthKeyUnregisteredError,
            UserDeactivatedBanError,
            SessionRevokedError,
            SessionExpiredError,
            UserDeactivatedError,
            AuthKeyInvalidError,
            AuthKeyPermEmptyError,
            AuthKeyError,
        ),
    ):
        return TelegramAuthError(f"Telegram session rejected: {type(exc).__name__}")
    if isinstance(exc, (FloodError, FloodWaitError, SlowModeWaitError, FloodPremiumWaitError)):
        wait_raw = getattr(exc, "seconds", 0)
        wait_sec = int(wait_raw) if isinstance(wait_raw, (int, float)) else 0
        return TelegramFloodWaitError(wait_sec)
    if isinstance(
        exc,
        (
            UsernameNotOccupiedError,
            UsernameInvalidError,
            ChatWriteForbiddenError,
            UserIsBlockedError,
            ChannelPrivateError,
            InputUserDeactivatedError,
        ),
    ):
        return TelegramTargetBlockedError(f"Telegram target inaccessible: {type(exc).__name__}")
    return Retryable(f"Telegram request failed: {type(exc).__name__}")


def _extract_filename(raw_msg: object) -> str | None:
    file_obj = getattr(raw_msg, "file", None)
    name = getattr(file_obj, "name", None) if file_obj is not None else None
    if isinstance(name, str) and name.strip():
        return name.strip()
    doc = getattr(raw_msg, "document", None)
    attrs = getattr(doc, "attributes", None) if doc is not None else None
    if isinstance(attrs, Sequence):
        for attr in attrs:
            cand = getattr(attr, "file_name", None)
            if isinstance(cand, str) and cand.strip():
                return cand.strip()
    return None


def _is_non_doc_media(raw_msg: object) -> bool:
    return any(bool(getattr(raw_msg, attr, None)) for attr in NON_DOC_MEDIA_ATTRS)


@dataclass(frozen=True)
class EntityProxy:
    raw: object
    entity_id: int
    username: str | None
    is_bot: bool
    is_group: bool


def _marked_entity_id(raw: object, dialog_id: int | None) -> int:
    if isinstance(dialog_id, int):
        return dialog_id
    raw_id = getattr(raw, "id", 0)
    entity_id = int(raw_id) if isinstance(raw_id, int) else 0
    if entity_id <= 0:
        return entity_id
    cls_name = type(raw).__name__
    if cls_name == "Channel" or bool(getattr(raw, "megagroup", False)):
        return -CHANNEL_ID_OFFSET - entity_id
    return -entity_id if cls_name == "Chat" else entity_id


def wrap_entity(raw: object, *, dialog_id: int | None = None) -> EntityProxy:
    entity_id = _marked_entity_id(raw, dialog_id)
    raw_user = getattr(raw, "username", None)
    username = raw_user.lower() if isinstance(raw_user, str) and raw_user else None
    is_bot = bool(getattr(raw, "bot", False))
    cls_name = type(raw).__name__
    is_group = cls_name in {"Chat", "Channel"} or bool(getattr(raw, "megagroup", False))
    return EntityProxy(raw, entity_id, username, is_bot, is_group)


class ButtonProxy:
    def __init__(self, raw: object) -> None:
        self._raw = raw
        raw_text = getattr(raw, "text", "")
        self.text: str = raw_text if isinstance(raw_text, str) else ""
        raw_url = getattr(raw, "url", None)
        self.url: str | None = raw_url if isinstance(raw_url, str) and raw_url else None

    async def click(self) -> str | None:
        click_fn = getattr(self._raw, "click", None)
        if not callable(click_fn):
            return None
        try:
            answer = click_fn()
            if inspect.isawaitable(answer):
                answer = await answer
        except telethon_rpc_errors() as exc:
            raise translate_telethon_error(exc) from exc
        msg = getattr(answer, "message", None)
        return msg if isinstance(msg, str) and msg.strip() else None


def _wrap_buttons(raw_msg: object) -> tuple[tuple[TelegramButtonProtocol, ...], ...]:
    raw_rows = getattr(raw_msg, "buttons", None)
    if not isinstance(raw_rows, Sequence):
        return ()
    return tuple(
        tuple(ButtonProxy(btn) for btn in row) for row in raw_rows if isinstance(row, Sequence)
    )


@dataclass(frozen=True)
class MessageProxy:
    raw: object
    msg_id: int
    raw_text: str
    out: bool
    reply_to_msg_id: int | None
    file_name: str | None
    mime_type: str | None
    file_size: int | None
    has_document: bool
    is_media_non_doc: bool
    buttons: tuple[tuple[TelegramButtonProtocol, ...], ...]


def wrap_message(raw: object) -> MessageProxy:
    raw_id = getattr(raw, "id", 0)
    raw_text = getattr(raw, "raw_text", "")
    reply_id = getattr(raw, "reply_to_msg_id", None)
    doc = getattr(raw, "document", None)
    file_obj = getattr(raw, "file", None)
    mime = getattr(doc, "mime_type", None) or getattr(file_obj, "mime_type", None)
    size = getattr(doc, "size", None) or getattr(file_obj, "size", None)
    return MessageProxy(
        raw=raw,
        msg_id=int(raw_id) if isinstance(raw_id, int) else 0,
        raw_text=raw_text if isinstance(raw_text, str) else "",
        out=bool(getattr(raw, "out", False)),
        reply_to_msg_id=int(reply_id) if isinstance(reply_id, int) else None,
        file_name=_extract_filename(raw),
        mime_type=mime if isinstance(mime, str) else None,
        file_size=int(size) if isinstance(size, int) else None,
        has_document=doc is not None,
        is_media_non_doc=_is_non_doc_media(raw),
        buttons=_wrap_buttons(raw),
    )
