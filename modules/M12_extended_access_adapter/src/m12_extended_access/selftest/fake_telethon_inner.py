import asyncio
from dataclasses import dataclass

from telethon.errors import (
    ApiIdInvalidError,
    PasswordHashInvalidError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
    UsernameNotOccupiedError,
)

from m12_extended_access.adapters.telegram_docs import TelegramAdapterTiming
from m12_extended_access.selftest.fake_telegram import (
    FakeClock,
    FakeEntity,
    FakeMessage,
    FakeTelegramClient,
)
from m12_extended_access.telegram.auth_client import TelethonAuthClient


@dataclass
class StubAuthEntity:
    id: int
    first_name: str | None = None
    username: str | None = None
    bot: bool = True


@dataclass
class StubAuthMessage:
    id: int
    out: bool


@dataclass
class _SentCodeStub:
    phone_code_hash: str


class FakeTelethonInner:
    def __init__(
        self,
        api_hash: str,
        *,
        valid_api_hash: str,
        valid_password: str,
        require_2fa: bool = False,
        gate: tuple[asyncio.Event, asyncio.Event] | None = None,
    ) -> None:
        self.api_hash = api_hash
        self.valid_api_hash = valid_api_hash
        self.valid_password = valid_password
        self.require_2fa = require_2fa
        self.gate = gate
        self.authorized = True

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        return None

    async def is_user_authorized(self) -> bool:
        if self.api_hash != self.valid_api_hash:
            raise ApiIdInvalidError(request=None)
        return self.authorized

    async def send_code_request(self, phone: str) -> object:
        _ = phone
        if self.gate is not None:
            self.gate[0].set()
            await self.gate[1].wait()
        if self.api_hash != self.valid_api_hash:
            raise ApiIdInvalidError(request=None)
        return _SentCodeStub(phone_code_hash="hash-1")

    async def sign_in(
        self,
        phone: str | None = None,
        code: str | int | None = None,
        *,
        password: str | None = None,
        phone_code_hash: str | None = None,
    ) -> object:
        _ = (phone, phone_code_hash)
        if password is not None:
            if password != self.valid_password:
                raise PasswordHashInvalidError(request=None)
            self.authorized = True
            return object()
        if str(code) != "12345":
            raise PhoneCodeInvalidError(request=None)
        if self.require_2fa:
            raise SessionPasswordNeededError(request=None)
        self.authorized = True
        return object()

    async def get_entity(self, entity: object) -> object:
        if str(entity) == "docs_bot":
            return StubAuthEntity(id=10, first_name="Docs Bot", username="docs_bot")
        raise UsernameNotOccupiedError(request=None)

    async def get_dialogs(self, limit: int | None = None) -> list[object]:
        _ = limit
        return []

    async def send_message(self, entity: object, message: str = "") -> object:
        _ = (entity, message)
        return StubAuthMessage(id=1, out=True)

    async def get_messages(
        self,
        entity: object,
        limit: int | None = None,
        *,
        min_id: int = 0,
        reverse: bool = False,
    ) -> list[object]:
        _ = (entity, limit, min_id, reverse)
        return [StubAuthMessage(id=2, out=False)]


class SessionTrackingAuthClient(TelethonAuthClient):
    def __init__(
        self,
        api_id: int,
        api_hash: str,
        session_value: str,
        inner_client: FakeTelethonInner,
    ) -> None:
        super().__init__(api_id, api_hash, None, inner_client=inner_client)
        self._exported_session = session_value

    def export_session(self) -> str:
        return self._exported_session


def sample_acceptance_pdf() -> bytes:
    return b"%PDF-1.7\n" + (b"A" * 12000)


def fast_acceptance_timing(clock: FakeClock) -> TelegramAdapterTiming:
    return TelegramAdapterTiming(
        query_reply_timeout_seconds=1.0,
        download_reply_timeout_seconds=1.0,
        poll_interval_seconds=0.1,
        start_pause_seconds=0.0,
        captcha_wait_seconds=0.0,
        min_target_interval_seconds=0.0,
        monotonic=clock.monotonic,
        sleeper=clock.sleep,
    )


def build_acceptance_bot_client(abort_err: Exception | None = None) -> FakeTelegramClient:
    def _handle(client: FakeTelegramClient, handle: str, sent: FakeMessage) -> None:
        client.next_id += 1
        mid = client.next_id
        if sent.raw_text == "/start":
            client.push_reply(handle, FakeMessage(msg_id=mid, raw_text="Ready"))
        elif sent.raw_text == "10.1038/nature12373":
            pdf = sample_acceptance_pdf()
            msg = FakeMessage(
                msg_id=mid, file_name="n.pdf", file_size=len(pdf), has_document=True, payload=pdf
            )
            client.push_reply(handle, msg)
        else:
            client.push_reply(handle, FakeMessage(msg_id=mid, raw_text="Not found"))

    ents = {
        "docs_bot": FakeEntity(entity_id=10, username="docs_bot", is_bot=True),
        "backup_bot": FakeEntity(entity_id=11, username="backup_bot", is_bot=True),
    }
    client = FakeTelegramClient(entities=ents, handler=_handle, chunk_size=2048)
    client.abort_download_error = abort_err
    return client
