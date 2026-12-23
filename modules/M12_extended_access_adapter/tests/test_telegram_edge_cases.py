import asyncio
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from pydantic import SecretStr
from telethon.errors import ApiIdInvalidError, InvalidBufferError, InvalidChecksumError

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.contracts import AcquisitionTarget
from m12_extended_access.adapters.telegram_docs import TelegramDocsAdapter
from m12_extended_access.contracts import TelegramApiError
from m12_extended_access.selftest.fake_telegram import (
    FakeAuthClient,
    FakeClock,
    FakeEntity,
    FakeMessage,
    FakeTelegramClient,
)
from m12_extended_access.selftest.fake_telethon_inner import fast_acceptance_timing
from m12_extended_access.telegram.auth_client import TelethonAuthClient
from m12_extended_access.telegram.lock import TelegramSessionLock
from m12_extended_access.telegram.manager import create_telegram_manager
from m12_extended_access.telegram.models import (
    TelegramCredentials,
    TelegramSettings,
    TelegramTargetSpec,
)
from m12_extended_access.telegram.protocol import TelegramAuthError
from m12_extended_access.telegram.proxies import translate_telethon_error
from m12_extended_access.telegram.store import save_settings

API_HASH: str = "0123456789abcdef0123456789abcdef"


@dataclass
class _KindEntity:
    id: int
    title: str | None = None
    first_name: str | None = None
    username: str | None = None
    bot: bool = False
    megagroup: bool = False


class _ErrorInnerClient:
    def __init__(self, exc: Exception | None = None, entity: object | None = None) -> None:
        self.exc = exc
        self.entity = entity
        self.sent: list[str] = []

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        return None

    async def is_user_authorized(self) -> bool:
        return True

    async def send_code_request(self, phone: str) -> object:
        _ = phone
        if self.exc is not None:
            raise self.exc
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
        if self.exc is not None:
            raise self.exc
        return object()

    async def get_entity(self, entity: object) -> object:
        _ = entity
        if self.exc is not None:
            raise self.exc
        if self.entity is None:
            raise ValueError
        return self.entity

    async def get_dialogs(self, limit: int | None = None) -> list[object]:
        _ = limit
        return []

    async def send_message(self, entity: object, message: str = "") -> object:
        _ = entity
        self.sent.append(message)
        return object()

    async def get_messages(
        self,
        entity: object,
        limit: int | None = None,
        *,
        min_id: int = 0,
        reverse: bool = False,
    ) -> list[object]:
        _ = (entity, limit, min_id, reverse)
        return []


@pytest.fixture
def edge_ctx(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        yield ctx


def _seed(root: Path, handles: tuple[str, ...] = ("bot_a", "bot_b")) -> None:
    creds = TelegramCredentials(api_id=123456, api_hash=SecretStr(API_HASH), phone="+5511998877665")
    targets = tuple(TelegramTargetSpec(handle=h, kind="bot", enabled=True) for h in handles)
    save_settings(
        root,
        TelegramSettings(
            enabled=True,
            credentials=creds,
            session=SecretStr("1EdgeSessionToken"),
            logged_in_at="2026-12-20T18:00:00Z",
            targets=targets,
        ),
    )


def test_mid_build_auth_error_latches_closes_and_skips_backup(edge_ctx: RuntimeContext) -> None:
    _seed(edge_ctx.paths.repo_root)
    clock = FakeClock()

    def _revoke(client: FakeTelegramClient, handle: str, sent: FakeMessage) -> None:
        _ = (client, handle)
        if sent.raw_text != "/start":
            msg = "session revoked mid-build"
            raise TelegramAuthError(msg)

    fake = FakeTelegramClient(
        entities={
            "bot_a": FakeEntity(1, "bot_a", is_bot=True),
            "bot_b": FakeEntity(2, "bot_b", is_bot=True),
        },
        handler=_revoke,
    )
    adapter = TelegramDocsAdapter(
        edge_ctx, client_factory=lambda _s: fake, timing=fast_acceptance_timing(clock)
    )
    target = AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/revoked"),
        source_kind="academic_paper",
        title="Revoked",
        doi="10.1000/revoked",
    )
    try:
        assert adapter.find(target).status == "unavailable"
        assert fake.disconnected == 1
        assert [r.handle for r in fake.sent if r.text != "/start"] == ["bot_a"]
        assert adapter.find(target).status == "unavailable"
        assert [r.handle for r in fake.sent if r.text != "/start"] == ["bot_a"]
    finally:
        adapter.close()


def test_transport_buffer_errors_api_id_and_probe_kind_mismatch() -> None:
    assert isinstance(translate_telethon_error(ApiIdInvalidError(request=None)), TelegramAuthError)
    for exc in (InvalidBufferError(b"bad"), InvalidChecksumError(1, 2)):
        client = TelethonAuthClient(123456, API_HASH, None, inner_client=_ErrorInnerClient(exc=exc))
        with pytest.raises(TelegramApiError) as err_send:
            asyncio.run(client.send_code_request("+5511998877665"))
        assert err_send.value.status_code == 502
        with pytest.raises(TelegramApiError) as err_code:
            asyncio.run(client.sign_in_code("+5511998877665", "12345", "h"))
        assert err_code.value.status_code == 502
        probe = asyncio.run(client.probe_target("docs_bot", "bot", 0.2))
        assert (probe.ok, probe.status) == (False, "bot never answered")

    group_inner = _ErrorInnerClient(entity=_KindEntity(id=99, title="Grp", megagroup=True))
    group_probe = asyncio.run(
        TelethonAuthClient(123456, API_HASH, None, inner_client=group_inner).probe_target(
            "my_group", "bot", 0.2
        )
    )
    assert (group_probe.ok, group_probe.status, group_inner.sent) == (
        False,
        "handle is not a bot",
        [],
    )
    bot_inner = _ErrorInnerClient(entity=_KindEntity(id=55, first_name="Bot", bot=True))
    bot_probe = asyncio.run(
        TelethonAuthClient(123456, API_HASH, None, inner_client=bot_inner).probe_target(
            "docs_bot", "group", 0.2
        )
    )
    assert (bot_probe.ok, bot_probe.status) == (False, "handle is not a group")


def test_save_and_test_lock_contention_do_not_consume_cooldown(edge_ctx: RuntimeContext) -> None:
    _seed(edge_ctx.paths.repo_root, ("docs_bot",))
    clock = [1000.0]
    mgr = create_telegram_manager(
        edge_ctx,
        auth_client_factory=lambda _i, _h, _s: FakeAuthClient(),
        monotonic=lambda: clock[0],
    )
    with TelegramSessionLock(edge_ctx.paths.repo_root).acquire():
        with pytest.raises(TelegramApiError) as save_err:
            asyncio.run(
                mgr.save(
                    enabled=True,
                    targets=[{"handle": "docs_bot", "kind": "bot", "enabled": True}],
                    supported_identifiers=["doi"],
                )
            )
        assert save_err.value.status_code == 409
        with pytest.raises(TelegramApiError) as test_err:
            asyncio.run(mgr.test_connection([{"handle": "docs_bot", "kind": "bot"}]))
        assert test_err.value.status_code == 409
    immediate = asyncio.run(mgr.test_connection([{"handle": "docs_bot", "kind": "bot"}]))
    assert (immediate.ok, immediate.status) == (True, "ok")
