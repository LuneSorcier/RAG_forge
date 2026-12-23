from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import override

import pytest
from pydantic import SecretStr

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.contracts import AcquisitionTarget
from m12_extended_access.adapters.telegram_docs import TelegramAdapterTiming, TelegramDocsAdapter
from m12_extended_access.api import (
    build_extended_access,
    check_endpoints,
    close_extended_access,
    requires_browser,
)
from m12_extended_access.config_loading import endpoint_order, load_sources_config
from m12_extended_access.contracts import HandoffDecision, HandoffNotice, OperatorHandoff
from m12_extended_access.selftest.fake_telegram import (
    FakeClock,
    FakeEntity,
    FakeMessage,
    FakeTelegramClient,
)
from m12_extended_access.telegram.config_writer import sync_extended_sources_config
from m12_extended_access.telegram.lock import TelegramSessionLock
from m12_extended_access.telegram.models import (
    TelegramCredentials,
    TelegramSettings,
    TelegramTargetSpec,
)
from m12_extended_access.telegram.protocol import (
    TelegramAuthError,
    TelegramEntityProtocol,
    TelegramFloodWaitError,
    TelegramMessageProtocol,
)
from m12_extended_access.telegram.store import save_settings

API_HASH_HEX: str = "0123456789abcdef0123456789abcdef"
PHONE_VALUE: str = "+5511998877665"
SESSION_VALUE: str = "1ApWapzMBu-mock-telethon-session-token-xyz"


def _pdf_payload() -> bytes:
    return b"%PDF-1.7\n" + (b"A" * 10_000) + b"\n%%EOF\n"


class _SkipHandoff(OperatorHandoff):
    @override
    def request(self, notice: HandoffNotice) -> HandoffDecision:
        _ = notice
        return HandoffDecision(action="skip")


@pytest.fixture
def runtime_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        yield context


def _save_settings(
    context: RuntimeContext, targets: tuple[TelegramTargetSpec, ...]
) -> TelegramSettings:
    settings = TelegramSettings(
        enabled=True,
        credentials=TelegramCredentials(
            api_id=123456, api_hash=SecretStr(API_HASH_HEX), phone=PHONE_VALUE
        ),
        session=SecretStr(SESSION_VALUE),
        logged_in_at="2026-12-20T12:00:00Z",
        targets=targets,
    )
    save_settings(context.paths.repo_root, settings, context=context)
    return settings


def _timing(clock: FakeClock, max_queries: int = 40) -> TelegramAdapterTiming:
    return TelegramAdapterTiming(
        query_reply_timeout_seconds=0.3,
        download_reply_timeout_seconds=90.0,
        poll_interval_seconds=0.1,
        start_pause_seconds=0.05,
        captcha_wait_seconds=10.0,
        min_target_interval_seconds=8.0,
        max_queries_per_run=max_queries,
        sleeper=clock.sleep,
        monotonic=clock.monotonic,
    )


def _target(doi: str) -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId(f"doi:{doi}"),
        source_kind="academic_paper",
        title="Limits Research",
        authors=("Ada Lovelace",),
        publication_year=2023,
        doi=doi,
    )


def _build_rate_limit_client() -> FakeTelegramClient:
    payload = _pdf_payload()
    flood_flag = [False]

    def _handle(client: FakeTelegramClient, handle: str, sent_msg: FakeMessage) -> None:
        if sent_msg.raw_text == "/start" or handle == "silent_bot":
            return
        if not flood_flag[0]:
            flood_flag[0] = True
            raise TelegramFloodWaitError(3)
        client.push_reply(
            handle,
            FakeMessage(
                msg_id=sent_msg.msg_id + 1,
                file_name="ok.pdf",
                mime_type="application/pdf",
                file_size=len(payload),
                has_document=True,
                payload=payload,
            ),
        )

    return FakeTelegramClient(
        entities={
            "silent_bot": FakeEntity(11, "silent_bot", is_bot=True),
            "ok_bot": FakeEntity(12, "ok_bot", is_bot=True),
        },
        handler=_handle,
    )


def _miss_handler(client: FakeTelegramClient, handle: str, sent_msg: FakeMessage) -> None:
    if sent_msg.raw_text != "/start":
        client.push_reply(handle, FakeMessage(msg_id=sent_msg.msg_id + 1, raw_text="Not found"))


def test_rate_limit_flood_wait_and_degraded_skip(runtime_context: RuntimeContext) -> None:
    targets = (
        TelegramTargetSpec(handle="silent_bot", kind="bot"),
        TelegramTargetSpec(handle="ok_bot", kind="bot"),
    )
    _save_settings(runtime_context, targets)
    clock = FakeClock()
    client = _build_rate_limit_client()
    adapter = TelegramDocsAdapter(
        runtime_context, client_factory=lambda _s: client, timing=_timing(clock)
    )
    try:
        assert adapter.find(_target("10.1000/rl.1")).status == "local_file"
        assert adapter.find(_target("10.1000/rl.2")).status == "local_file"
        assert adapter.find(_target("10.1000/rl.3")).status == "local_file"
    finally:
        adapter.close()
    silent_queries = [
        r.text for r in client.sent if r.handle == "silent_bot" and r.text != "/start"
    ]
    assert len(silent_queries) == 2
    assert any(delay >= 3.0 for delay in clock.sleeps)
    assert any(delay >= 7.0 for delay in clock.sleeps)


def test_hard_query_cap_and_lock_release(runtime_context: RuntimeContext) -> None:
    _save_settings(runtime_context, (TelegramTargetSpec(handle="cap_bot", kind="bot"),))
    clock = FakeClock()
    client = FakeTelegramClient(
        entities={"cap_bot": FakeEntity(99, "cap_bot", is_bot=True)}, handler=_miss_handler
    )
    adapter = TelegramDocsAdapter(
        runtime_context, client_factory=lambda _s: client, timing=_timing(clock, max_queries=2)
    )
    try:
        assert adapter.find(_target("10.1000/c.1")).status == "unavailable"
        assert adapter.find(_target("10.1000/c.2")).status == "unavailable"
    finally:
        adapter.close()
    sent_queries = [r.text for r in client.sent if r.text != "/start"]
    assert len(sent_queries) == 2
    with TelegramSessionLock(runtime_context.paths.repo_root).acquire():
        assert client.disconnected == 1


def test_auth_failure_latches_and_skips_reconnect(runtime_context: RuntimeContext) -> None:
    _save_settings(runtime_context, (TelegramTargetSpec(handle="auth_bot", kind="bot"),))
    clock = FakeClock()
    calls: list[int] = []

    def _fail_auth(_settings: TelegramSettings) -> FakeTelegramClient:
        calls.append(1)
        msg = "revoked"
        raise TelegramAuthError(msg)

    adapter = TelegramDocsAdapter(runtime_context, client_factory=_fail_auth, timing=_timing(clock))
    try:
        assert adapter.find(_target("10.1000/a.1")).status == "unavailable"
        assert adapter.find(_target("10.1000/a.2")).status == "unavailable"
    finally:
        adapter.close()
    assert len(calls) == 1


def test_group_configured_as_bot_never_receives_start(runtime_context: RuntimeContext) -> None:
    _save_settings(runtime_context, (TelegramTargetSpec(handle="public_group", kind="bot"),))
    clock = FakeClock()
    client = FakeTelegramClient(
        entities={"public_group": FakeEntity(-100999, "public_group", is_bot=False, is_group=True)},
        handler=lambda _c, _h, _m: None,
    )
    adapter = TelegramDocsAdapter(
        runtime_context, client_factory=lambda _s: client, timing=_timing(clock)
    )
    try:
        assert adapter.find(_target("10.1000/grp")).status == "unavailable"
    finally:
        adapter.close()
    assert client.sent == []


def test_config_health_and_static_dispatch_decoupled_from_browser(
    runtime_context: RuntimeContext,
) -> None:
    settings = _save_settings(
        runtime_context,
        (
            TelegramTargetSpec(handle="bot_one", kind="bot"),
            TelegramTargetSpec(handle="bot_two", kind="bot"),
        ),
    )
    sync_extended_sources_config(runtime_context.paths.repo_root, settings)
    mirrors_file = runtime_context.paths.extended_sources_mirrors_file
    mirrors_file.parent.mkdir(parents=True, exist_ok=True)
    mirrors_file.write_text("tg://mirror_should_not_attach\n", encoding="utf-8")

    cfg = load_sources_config(runtime_context)
    assert cfg is not None
    entry = cfg.sources["telegram_docs"]
    assert endpoint_order(entry, ("tg://mirror_should_not_attach",)) == (
        "tg://bot_one",
        "tg://bot_two",
    )
    assert requires_browser(runtime_context) is False
    reports = check_endpoints(runtime_context)
    assert len(reports) == 1
    assert reports[0].source_name == "telegram_docs"
    assert reports[0].status == "healthy"
    port = build_extended_access(runtime_context, _SkipHandoff(), "full_auto", reports)
    try:
        assert isinstance(port, TelegramDocsAdapter)
    finally:
        close_extended_access(port)


class _PollFloodClient(FakeTelegramClient):
    def __init__(self, flood_waits: list[int], entity: FakeEntity, payload: bytes) -> None:
        super().__init__(
            entities={entity.username or "": entity},
            handler=lambda cli, handle, sent: (
                None
                if sent.raw_text == "/start"
                else cli.push_reply(
                    handle,
                    FakeMessage(
                        msg_id=sent.msg_id + 1,
                        file_name="paper.pdf",
                        mime_type="application/pdf",
                        file_size=len(payload),
                        has_document=True,
                        payload=payload,
                    ),
                )
            ),
        )
        self._remaining_waits = list(flood_waits)

    @override
    async def get_messages(
        self,
        entity: TelegramEntityProtocol,
        *,
        min_id: int = 0,
        limit: int = 20,
        reverse: bool = True,
    ) -> Sequence[TelegramMessageProtocol]:
        if self._remaining_waits:
            raise TelegramFloodWaitError(self._remaining_waits.pop(0))
        return await super().get_messages(entity, min_id=min_id, limit=limit, reverse=reverse)


def test_poll_reply_retries_short_flood_waits_and_uses_slower_default_interval(
    runtime_context: RuntimeContext,
) -> None:
    assert TelegramAdapterTiming().poll_interval_seconds >= 1.5
    _save_settings(runtime_context, (TelegramTargetSpec(handle="flood_bot", kind="bot"),))
    clock = FakeClock()
    client = _PollFloodClient([7, 8], FakeEntity(44, "flood_bot", is_bot=True), _pdf_payload())
    adapter = TelegramDocsAdapter(
        runtime_context, client_factory=lambda _s: client, timing=_timing(clock)
    )
    try:
        outcome = adapter.find(_target("10.1000/poll.flood"))
    finally:
        adapter.close()
    assert outcome.status == "local_file"
    assert [delay for delay in clock.sleeps if delay >= 7.0] == [7.0, 8.0]
