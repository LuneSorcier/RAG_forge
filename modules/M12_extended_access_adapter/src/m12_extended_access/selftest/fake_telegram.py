from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass

from m12_extended_access.contracts import TelegramAuthClientProtocol, TelegramProbeOutcome
from m12_extended_access.telegram.protocol import (
    TelegramButtonProtocol,
    TelegramEntityProtocol,
    TelegramMessageProtocol,
)


@dataclass
class FakeEntity:
    entity_id: int
    username: str | None = None
    is_bot: bool = True
    is_group: bool = False


@dataclass
class FakeButton:
    text: str
    url: str | None = None
    click_reply: str | None = None
    on_click: Callable[[], None] | None = None
    clicked: int = 0

    async def click(self) -> str | None:
        self.clicked += 1
        if self.on_click is not None:
            self.on_click()
        return self.click_reply


@dataclass
class FakeMessage:
    msg_id: int
    raw_text: str = ""
    out: bool = False
    reply_to_msg_id: int | None = None
    file_name: str | None = None
    mime_type: str | None = None
    file_size: int | None = None
    has_document: bool = False
    is_media_non_doc: bool = False
    payload: bytes = b""
    buttons: tuple[tuple[TelegramButtonProtocol, ...], ...] = ()


@dataclass(frozen=True)
class SentRecord:
    handle: str
    text: str
    reply_to: int | None


class FakeTelegramClient:
    def __init__(
        self,
        entities: dict[str, FakeEntity],
        handler: Callable[["FakeTelegramClient", str, FakeMessage], None],
        *,
        fail_first_entity_lookup: set[str] | None = None,
        chunk_size: int = 4096,
    ) -> None:
        self.entities = entities
        self.handler = handler
        self.authorized: bool = True
        self.connected: bool = False
        self.disconnected: int = 0
        self.dialogs_calls: int = 0
        self.fail_first_entity_lookup: set[str] = (
            set(fail_first_entity_lookup) if fail_first_entity_lookup is not None else set()
        )
        self.sent: list[SentRecord] = []
        self.inbox: dict[str, list[FakeMessage]] = {}
        self.next_id: int = 100
        self.chunk_size: int = chunk_size
        self.abort_download_error: Exception | None = None
        self.stream_closed: int = 0

    def push_reply(self, handle: str, msg: FakeMessage) -> None:
        self.inbox.setdefault(handle, []).append(msg)

    async def connect(self) -> None:
        self.connected = True

    async def disconnect(self) -> None:
        self.connected = False
        self.disconnected += 1

    async def is_user_authorized(self) -> bool:
        return self.authorized

    async def get_entity(self, target_ref: str | int) -> TelegramEntityProtocol:
        key = str(target_ref)
        if key in self.fail_first_entity_lookup:
            self.fail_first_entity_lookup.remove(key)
            raise ValueError(key)
        if key not in self.entities:
            raise ValueError(key)
        return self.entities[key]

    async def get_dialogs(self, limit: int = 200) -> Sequence[TelegramEntityProtocol]:
        _ = limit
        self.dialogs_calls += 1
        return tuple(self.entities.values())

    async def send_message(
        self,
        entity: TelegramEntityProtocol,
        message: str,
        *,
        reply_to: int | None = None,
    ) -> TelegramMessageProtocol:
        handle = entity.username or str(entity.entity_id)
        self.next_id += 1
        sent_msg = FakeMessage(
            msg_id=self.next_id, raw_text=message, out=True, reply_to_msg_id=reply_to
        )
        self.sent.append(SentRecord(handle=handle, text=message, reply_to=reply_to))
        self.inbox.setdefault(handle, []).append(sent_msg)
        self.handler(self, handle, sent_msg)
        return sent_msg

    async def get_messages(
        self,
        entity: TelegramEntityProtocol,
        *,
        min_id: int = 0,
        limit: int = 20,
        reverse: bool = True,
    ) -> Sequence[TelegramMessageProtocol]:
        handle = entity.username or str(entity.entity_id)
        items = [msg for msg in self.inbox.get(handle, []) if msg.msg_id > min_id]
        items.sort(key=lambda item: item.msg_id, reverse=not reverse)
        return tuple(items[:limit])

    async def get_message_by_id(
        self,
        entity: TelegramEntityProtocol,
        message_id: int,
    ) -> TelegramMessageProtocol | None:
        handle = entity.username or str(entity.entity_id)
        for msg in self.inbox.get(handle, []):
            if msg.msg_id == message_id:
                return msg
        return None

    def iter_download(
        self,
        message: TelegramMessageProtocol,
    ) -> AsyncIterator[bytes]:
        payload = message.payload if isinstance(message, FakeMessage) else b""
        client = self

        async def _stream() -> AsyncIterator[bytes]:
            try:
                for offset in range(0, len(payload), client.chunk_size):
                    if client.abort_download_error is not None and offset > 0:
                        raise client.abort_download_error
                    yield payload[offset : offset + client.chunk_size]
            finally:
                client.stream_closed += 1

        return _stream()


class FakeClock:
    def __init__(self) -> None:
        self.now: float = 100.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class FakeAuthClient(TelegramAuthClientProtocol):
    def __init__(
        self,
        *,
        authorized: bool = False,
        require_2fa: bool = False,
        probes: dict[str, TelegramProbeOutcome] | None = None,
    ) -> None:
        self.authorized = authorized
        self.require_2fa = require_2fa
        self.valid_password = "secret-2fa"
        self.session_value = "1FakeSessionValue"
        self.probes = probes or {}
        self.disconnected = 0
        self.auth_checks = 0

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        self.disconnected += 1

    async def is_user_authorized(self) -> bool:
        self.auth_checks += 1
        return self.authorized

    async def send_code_request(self, phone: str) -> str:
        _ = phone
        return "fake-phone-hash"

    async def sign_in_code(self, phone: str, code: str, phone_code_hash: str) -> str:
        _ = (phone, phone_code_hash)
        if code != "12345":
            return "invalid_code"
        if self.require_2fa:
            return "2fa_required"
        self.authorized = True
        return "ok"

    async def sign_in_password(self, password: str) -> str:
        if password != self.valid_password:
            return "invalid_password"
        self.authorized = True
        return "ok"

    def export_session(self) -> str:
        return self.session_value if self.authorized else "fake-temp-session"

    async def probe_target(
        self, handle: str, kind: str, timeout_seconds: float
    ) -> TelegramProbeOutcome:
        _ = (kind, timeout_seconds)
        default = TelegramProbeOutcome(ok=True, status="ok", display_name="Docs Bot")
        return self.probes.get(handle, default)
