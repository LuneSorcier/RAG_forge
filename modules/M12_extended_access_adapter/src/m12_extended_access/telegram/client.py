import binascii
import inspect
import logging
import struct
from collections.abc import AsyncIterator, Sequence

from telethon import TelegramClient
from telethon.sessions import StringSession

from m12_extended_access.telegram.models import TelegramSettings
from m12_extended_access.telegram.protocol import (
    TelegramAuthError,
    TelegramClientProtocol,
    TelegramEntityProtocol,
    TelegramMessageProtocol,
)
from m12_extended_access.telegram.proxies import (
    EntityProxy,
    MessageProxy,
    telethon_rpc_errors,
    translate_telethon_error,
    wrap_entity,
    wrap_message,
)


def _silent_telethon_logger() -> logging.Logger:
    logger = logging.getLogger("m12.telethon")
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
    logger.propagate = False
    return logger


class TelethonClientBridge:
    def __init__(self, settings: TelegramSettings) -> None:
        if settings.credentials is None or settings.session is None:
            msg = "Telegram credentials and session are required"
            raise TelegramAuthError(msg)
        try:
            session = StringSession(settings.session.get_secret_value())
        except (ValueError, struct.error, binascii.Error) as exc:
            msg = "Stored Telegram session string is invalid"
            raise TelegramAuthError(msg) from exc
        self._client = TelegramClient(
            session,
            settings.credentials.api_id,
            settings.credentials.api_hash.get_secret_value(),
            flood_sleep_threshold=0,
            receive_updates=False,
            base_logger=_silent_telethon_logger(),
        )

    async def connect(self) -> None:
        try:
            await self._client.connect()
        except telethon_rpc_errors() as exc:
            raise translate_telethon_error(exc) from exc

    async def disconnect(self) -> None:
        try:
            outcome = self._client.disconnect()
            if inspect.isawaitable(outcome):
                await outcome
        except telethon_rpc_errors():
            return

    async def is_user_authorized(self) -> bool:
        try:
            return await self._client.is_user_authorized()
        except telethon_rpc_errors() as exc:
            raise translate_telethon_error(exc) from exc

    async def get_entity(self, target_ref: str | int) -> TelegramEntityProtocol:
        try:
            raw = await self._client.get_entity(target_ref)
        except telethon_rpc_errors() as exc:
            raise translate_telethon_error(exc) from exc
        return wrap_entity(raw)

    async def get_dialogs(self, limit: int = 200) -> Sequence[TelegramEntityProtocol]:
        try:
            dialogs = await self._client.get_dialogs(limit=limit)
        except telethon_rpc_errors() as exc:
            raise translate_telethon_error(exc) from exc
        return tuple(
            wrap_entity(
                getattr(dialog, "entity", dialog),
                dialog_id=getattr(dialog, "id", None)
                if isinstance(getattr(dialog, "id", None), int)
                else None,
            )
            for dialog in dialogs
        )

    async def send_message(
        self,
        entity: TelegramEntityProtocol,
        message: str,
        *,
        reply_to: int | None = None,
    ) -> TelegramMessageProtocol:
        raw_entity = entity.raw if isinstance(entity, EntityProxy) else entity
        try:
            sent = await self._client.send_message(raw_entity, message, reply_to=reply_to)
        except telethon_rpc_errors() as exc:
            raise translate_telethon_error(exc) from exc
        return wrap_message(sent)

    async def get_messages(
        self,
        entity: TelegramEntityProtocol,
        *,
        min_id: int = 0,
        limit: int = 20,
        reverse: bool = True,
    ) -> Sequence[TelegramMessageProtocol]:
        raw_entity = entity.raw if isinstance(entity, EntityProxy) else entity
        try:
            raw_msgs = await self._client.get_messages(
                raw_entity, limit=limit, min_id=min_id, reverse=reverse
            )
        except telethon_rpc_errors() as exc:
            raise translate_telethon_error(exc) from exc
        if not isinstance(raw_msgs, Sequence):
            return ()
        return tuple(wrap_message(item) for item in raw_msgs if item is not None)

    async def get_message_by_id(
        self,
        entity: TelegramEntityProtocol,
        message_id: int,
    ) -> TelegramMessageProtocol | None:
        raw_entity = entity.raw if isinstance(entity, EntityProxy) else entity
        try:
            raw_msg = await self._client.get_messages(raw_entity, ids=message_id)
        except telethon_rpc_errors() as exc:
            raise translate_telethon_error(exc) from exc
        if raw_msg is None or isinstance(raw_msg, Sequence):
            return None
        return wrap_message(raw_msg)

    def iter_download(self, message: TelegramMessageProtocol) -> AsyncIterator[bytes]:
        raw_target = message.raw if isinstance(message, MessageProxy) else message
        client = self._client

        async def _stream() -> AsyncIterator[bytes]:
            iterator = client.iter_download(raw_target)
            try:
                async for chunk in iterator:
                    yield bytes(chunk)
            except telethon_rpc_errors() as exc:
                raise translate_telethon_error(exc) from exc
            finally:
                close_fn = getattr(iterator, "close", None)
                if callable(close_fn):
                    try:
                        res = close_fn()
                        if inspect.isawaitable(res):
                            await res
                    except telethon_rpc_errors():
                        pass

        return _stream()


def create_telethon_client(settings: TelegramSettings) -> TelegramClientProtocol:
    return TelethonClientBridge(settings)
