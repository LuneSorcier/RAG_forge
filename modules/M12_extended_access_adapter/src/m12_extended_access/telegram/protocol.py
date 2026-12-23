from collections.abc import AsyncIterator, Callable, Sequence
from typing import Protocol

from m12_extended_access.telegram.models import Retryable, TelegramSettings, TelegramSourceError

__all__ = (
    "TelegramAuthError",
    "TelegramButtonProtocol",
    "TelegramClientFactory",
    "TelegramClientProtocol",
    "TelegramEntityProtocol",
    "TelegramFloodWaitError",
    "TelegramMessageProtocol",
    "TelegramTargetBlockedError",
)


class TelegramAuthError(TelegramSourceError):
    pass


class TelegramTargetBlockedError(TelegramSourceError):
    pass


class TelegramFloodWaitError(Retryable):
    def __init__(self, seconds: int) -> None:
        self.seconds = max(0, seconds)
        super().__init__(f"Telegram flood wait requested: {self.seconds}s")


class TelegramEntityProtocol(Protocol):
    @property
    def entity_id(self) -> int: ...

    @property
    def username(self) -> str | None: ...

    @property
    def is_bot(self) -> bool: ...

    @property
    def is_group(self) -> bool: ...


class TelegramButtonProtocol(Protocol):
    @property
    def text(self) -> str: ...

    @property
    def url(self) -> str | None: ...

    async def click(self) -> str | None: ...


class TelegramMessageProtocol(Protocol):
    @property
    def msg_id(self) -> int: ...

    @property
    def raw_text(self) -> str: ...

    @property
    def out(self) -> bool: ...

    @property
    def reply_to_msg_id(self) -> int | None: ...

    @property
    def file_name(self) -> str | None: ...

    @property
    def mime_type(self) -> str | None: ...

    @property
    def file_size(self) -> int | None: ...

    @property
    def has_document(self) -> bool: ...

    @property
    def is_media_non_doc(self) -> bool: ...

    @property
    def buttons(self) -> tuple[tuple[TelegramButtonProtocol, ...], ...]: ...


class TelegramClientProtocol(Protocol):
    async def connect(self) -> None: ...

    async def disconnect(self) -> None: ...

    async def is_user_authorized(self) -> bool: ...

    async def get_entity(self, target_ref: str | int) -> TelegramEntityProtocol: ...

    async def get_dialogs(self, limit: int = 200) -> Sequence[TelegramEntityProtocol]: ...

    async def send_message(
        self,
        entity: TelegramEntityProtocol,
        message: str,
        *,
        reply_to: int | None = None,
    ) -> TelegramMessageProtocol: ...

    async def get_messages(
        self,
        entity: TelegramEntityProtocol,
        *,
        min_id: int = 0,
        limit: int = 20,
        reverse: bool = True,
    ) -> Sequence[TelegramMessageProtocol]: ...

    async def get_message_by_id(
        self,
        entity: TelegramEntityProtocol,
        message_id: int,
    ) -> TelegramMessageProtocol | None: ...

    def iter_download(self, message: TelegramMessageProtocol) -> AsyncIterator[bytes]: ...


type TelegramClientFactory = Callable[[TelegramSettings], TelegramClientProtocol]
