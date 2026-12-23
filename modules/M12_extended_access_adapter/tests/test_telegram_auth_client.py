import asyncio
from dataclasses import dataclass
from pathlib import Path

import pytest
from pydantic import SecretStr
from telethon.errors import (
    ApiIdInvalidError,
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
    UsernameNotOccupiedError,
)

from m02_runtime.api import open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.contracts import AcquisitionTarget
from m12_extended_access.adapters.telegram_docs import TelegramAdapterTiming, TelegramDocsAdapter
from m12_extended_access.selftest.fake_telegram import (
    FakeAuthClient,
    FakeClock,
    FakeEntity,
    FakeMessage,
    FakeTelegramClient,
)
from m12_extended_access.telegram.auth_client import TelethonAuthClient
from m12_extended_access.telegram.cache_lookup import connect_authorized_client
from m12_extended_access.telegram.manager import create_telegram_manager
from m12_extended_access.telegram.models import (
    TelegramCredentials,
    TelegramSettings,
    TelegramTargetSpec,
)
from m12_extended_access.telegram.polling import ExchangeState, resolve_target_entity
from m12_extended_access.telegram.protocol import TelegramAuthError
from m12_extended_access.telegram.proxies import wrap_entity
from m12_extended_access.telegram.store import save_settings, settings_file_path


@dataclass
class _StubEntity:
    id: int
    title: str | None = None
    first_name: str | None = None
    username: str | None = None
    bot: bool = False
    megagroup: bool = False


@dataclass
class _StubMsg:
    id: int
    out: bool


@dataclass
class _StubDialog:
    id: int
    entity: object


class _StubTelethonInner:
    def __init__(self) -> None:
        self.authorized = True
        self.entity: object | None = _StubEntity(id=1, first_name="Docs Bot", bot=True)
        self.dialogs: list[object] = []
        self.sent_texts: list[str] = []
        self.messages: list[_StubMsg] = [_StubMsg(id=2, out=False)]
        self.sign_in_exc: Exception | None = None
        self.entity_exc: Exception | None = None

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        return None

    async def is_user_authorized(self) -> bool:
        return self.authorized

    async def send_code_request(self, phone: str) -> object:
        _ = phone
        return object()

    async def sign_in(
        self,
        phone: str | None = None,
        code: str | int | None = None,
        *,
        password: str | None = None,
        phone_code_hash: str | None = None,
    ) -> object:
        _ = (phone, code, password, phone_code_hash)
        if self.sign_in_exc is not None:
            raise self.sign_in_exc
        return object()

    async def get_entity(self, entity: object) -> object:
        _ = entity
        if self.entity_exc is not None:
            raise self.entity_exc
        if self.entity is None:
            raise ValueError
        return self.entity

    async def get_dialogs(self, limit: int | None = None) -> list[object]:
        _ = limit
        return list(self.dialogs)

    async def send_message(self, entity: object, message: str = "") -> object:
        _ = entity
        self.sent_texts.append(message)
        return _StubMsg(id=1, out=True)

    async def get_messages(
        self,
        entity: object,
        limit: int | None = None,
        *,
        min_id: int = 0,
        reverse: bool = False,
    ) -> list[object]:
        _ = (entity, limit, min_id, reverse)
        return list(self.messages)


def _wrap(inner: _StubTelethonInner) -> TelethonAuthClient:
    return TelethonAuthClient(123456, "0123456789abcdef0123456789abcdef", None, inner_client=inner)


def test_sign_in_handles_2fa_before_unauthorized_and_bad_codes() -> None:
    inner = _StubTelethonInner()
    client = _wrap(inner)
    inner.sign_in_exc = SessionPasswordNeededError(request=None)
    assert asyncio.run(client.sign_in_code("+15551234567", "12345", "hash")) == "2fa_required"
    inner.sign_in_exc = PhoneCodeInvalidError(request=None)
    assert asyncio.run(client.sign_in_code("+15551234567", "00000", "hash")) == "invalid_code"
    inner.sign_in_exc = PasswordHashInvalidError(request=None)
    assert asyncio.run(client.sign_in_password("bad")) == "invalid_password"


def test_probe_bot_group_and_error_mappings() -> None:
    inner = _StubTelethonInner()
    client = _wrap(inner)
    ok_bot = asyncio.run(client.probe_target("docs_bot", "bot", 0.2))
    assert ok_bot.ok is True
    assert ok_bot.display_name == "Docs Bot"
    assert inner.sent_texts == ["/start"]

    inner.sent_texts.clear()
    inner.entity = _StubEntity(id=-1001234567890, title="Paper Group", megagroup=True)
    ok_group = asyncio.run(client.probe_target("-1001234567890", "group", 0.2))
    assert ok_group.ok is True
    assert ok_group.display_name == "Paper Group"
    assert inner.sent_texts == []

    inner.entity_exc = UsernameNotOccupiedError(request=None)
    assert asyncio.run(client.probe_target("missing_bot", "bot", 0.2)).status == "handle not found"

    inner.entity_exc = ApiIdInvalidError(request=None)
    assert (
        asyncio.run(client.probe_target("docs_bot", "bot", 0.2)).status
        == "api_id/api_hash rejected"
    )

    flood = FloodWaitError(request=None, capture=19)
    inner.entity_exc = flood
    assert (
        asyncio.run(client.probe_target("docs_bot", "bot", 0.2)).status
        == "flood-waited, retry in 19s"
    )


def test_numeric_group_id_matches_positive_telethon_channel_in_dialogs() -> None:
    inner = _StubTelethonInner()
    inner.entity = None
    channel_ent = _StubEntity(id=1234567890, title="Paper Supergroup", megagroup=True)
    inner.dialogs = [_StubDialog(id=-1001234567890, entity=channel_ent)]
    client = _wrap(inner)
    outcome = asyncio.run(client.probe_target("-1001234567890", "group", 0.2))
    assert (outcome.ok, outcome.display_name) == (True, "Paper Supergroup")
    wrapped = wrap_entity(channel_ent)
    assert wrapped.entity_id == -1001234567890

    bare_ent = FakeEntity(entity_id=1234567890, is_bot=False, is_group=True)
    fake = FakeTelegramClient(
        entities={"-1001234567890": bare_ent},
        handler=lambda _c, _h, _m: None,
        fail_first_entity_lookup={"-1001234567890"},
    )
    spec = TelegramTargetSpec(handle="-1001234567890", kind="group", enabled=True)
    resolved = asyncio.run(resolve_target_entity(fake, spec, ExchangeState({}, {}, {}, set())))
    assert resolved is bare_ent


def test_connect_authorized_client_disconnects_when_auth_check_raises() -> None:
    class _RaisingClient(FakeTelegramClient):
        async def is_user_authorized(self) -> bool:
            msg = "revoked"
            raise TelegramAuthError(msg)

    raising = _RaisingClient(entities={}, handler=lambda _c, _h, _m: None)
    creds = TelegramCredentials(
        api_id=123456,
        api_hash=SecretStr("0123456789abcdef0123456789abcdef"),
        phone="+5511998877665",
    )
    settings = TelegramSettings(enabled=True, credentials=creds, session=SecretStr("1S"))
    with pytest.raises(TelegramAuthError):
        asyncio.run(connect_authorized_client(lambda _s: raising, settings))
    assert raising.disconnected == 1


def test_prelogin_test_and_signout_corrupt_state(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        mgr = create_telegram_manager(ctx, auth_client_factory=lambda _i, _h, _s: FakeAuthClient())
        pre = asyncio.run(mgr.test_connection([{"handle": "docs_bot", "kind": "bot"}]))
        assert (pre.ok, mgr.get_state().status) == (False, "not_configured")
        cfg_file = settings_file_path(tmp_path)
        cfg_file.parent.mkdir(parents=True, exist_ok=True)
        cfg_file.write_text("{corrupt", encoding="utf-8")
        assert mgr.get_state().status == "session_invalid"
        asyncio.run(mgr.sign_out())
        assert not cfg_file.exists()
        assert mgr.get_state().status == "not_configured"


def test_save_propagates_supported_identifiers_to_adapter(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    creds = TelegramCredentials(
        api_id=123456,
        api_hash=SecretStr("0123456789abcdef0123456789abcdef"),
        phone="+5511998877665",
    )
    save_settings(tmp_path, TelegramSettings(credentials=creds, session=SecretStr("1Sess")))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        mgr = create_telegram_manager(ctx, auth_client_factory=lambda _i, _h, _s: FakeAuthClient())
        targets = [{"handle": "docs_bot", "kind": "bot", "enabled": True}]
        asyncio.run(mgr.save(enabled=True, targets=targets, supported_identifiers=["doi"]))
        bot = FakeEntity(entity_id=10, username="docs_bot", is_bot=True)

        def _reply_miss(c: FakeTelegramClient, h: str, _m: FakeMessage) -> None:
            c.next_id += 1
            c.push_reply(h, FakeMessage(msg_id=c.next_id, raw_text="Not found"))

        fake = FakeTelegramClient(entities={"docs_bot": bot}, handler=_reply_miss)
        clock = FakeClock()
        timing = TelegramAdapterTiming(
            query_reply_timeout_seconds=1.0,
            poll_interval_seconds=0.1,
            start_pause_seconds=0.0,
            min_target_interval_seconds=0.0,
            monotonic=clock.monotonic,
            sleeper=clock.sleep,
        )
        adapter = TelegramDocsAdapter(ctx, client_factory=lambda _s: fake, timing=timing)
        target = AcquisitionTarget(
            canonical_id=CanonicalSourceId("doi:10.1000/miss"),
            source_kind="academic_paper",
            title="Distinct Title Should Not Be Queried",
            doi="10.1000/miss",
        )
        try:
            adapter.find(target)
        finally:
            adapter.close()
        assert [rec.text for rec in fake.sent if rec.text != "/start"] == ["10.1000/miss"]
