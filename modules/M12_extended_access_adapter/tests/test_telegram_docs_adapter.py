import hashlib
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import SecretStr

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.contracts import AcquisitionTarget
from m12_extended_access.adapters.telegram_docs import TelegramAdapterTiming, TelegramDocsAdapter
from m12_extended_access.selftest.fake_telegram import (
    FakeClock,
    FakeEntity,
    FakeMessage,
    FakeTelegramClient,
)
from m12_extended_access.telegram.cache import CachedDownload, TelegramCache
from m12_extended_access.telegram.models import (
    TelegramCredentials,
    TelegramSettings,
    TelegramTargetSpec,
)
from m12_extended_access.telegram.protocol import TelegramClientProtocol
from m12_extended_access.telegram.store import save_settings

API_HASH_HEX: str = "0123456789abcdef0123456789abcdef"
PHONE_VALUE: str = "+5511998877665"
SESSION_VALUE: str = "1ApWapzMBu-mock-telethon-session-token-xyz"


def _pdf_payload() -> bytes:
    return b"%PDF-1.7\n" + (b"A" * 10_000) + b"\n%%EOF\n"


def _epub_payload() -> bytes:
    return b"PK\x03\x04" + (b"B" * 10_000)


@pytest.fixture
def runtime_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        yield context


def _save_ready_settings(
    context: RuntimeContext,
    targets: tuple[TelegramTargetSpec, ...],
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


def _fast_timing(clock: FakeClock) -> TelegramAdapterTiming:
    return TelegramAdapterTiming(
        query_reply_timeout_seconds=1.0,
        download_reply_timeout_seconds=90.0,
        poll_interval_seconds=0.1,
        start_pause_seconds=0.1,
        captcha_wait_seconds=10.0,
        min_target_interval_seconds=8.0,
        max_queries_per_run=40,
        sleeper=clock.sleep,
        monotonic=clock.monotonic,
    )


def _target(
    *,
    doi: str | None = "10.1000/test.1",
    isbn: str | None = None,
    title: str = "Deep Systems",
    authors: tuple[str, ...] = ("Ada Lovelace",),
    year: int | None = 2024,
) -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/test.1"),
        source_kind="academic_paper",
        title=title,
        authors=authors,
        publication_year=year,
        doi=doi,
        isbn=isbn,
    )


def _group_then_bot_handler(client: FakeTelegramClient, handle: str, sent_msg: FakeMessage) -> None:
    if handle == "-1001234567890":
        client.push_reply(handle, FakeMessage(msg_id=sent_msg.msg_id + 1, raw_text="random chat"))
        client.push_reply(
            handle,
            FakeMessage(
                msg_id=sent_msg.msg_id + 2, raw_text="Not found", reply_to_msg_id=sent_msg.msg_id
            ),
        )
    elif sent_msg.raw_text != "/start":
        payload = _pdf_payload()
        client.push_reply(
            handle,
            FakeMessage(
                msg_id=sent_msg.msg_id + 1,
                file_name="paper.pdf",
                mime_type="application/octet-stream",
                file_size=len(payload),
                has_document=True,
                payload=payload,
            ),
        )


def _epub_bot_handler(client: FakeTelegramClient, handle: str, sent_msg: FakeMessage) -> None:
    if sent_msg.raw_text == "/start":
        return
    payload = _epub_payload()
    client.push_reply(
        handle,
        FakeMessage(
            msg_id=sent_msg.msg_id + 1,
            file_name="book.epub",
            mime_type="application/epub+zip",
            file_size=len(payload),
            has_document=True,
            payload=payload,
        ),
    )


def test_unconfigured_settings_returns_skipped_unconfigured(
    runtime_context: RuntimeContext,
) -> None:
    calls: list[int] = []

    def _factory(_settings: TelegramSettings) -> TelegramClientProtocol:
        calls.append(1)
        msg = "Client must not be created when unconfigured"
        raise AssertionError(msg)

    adapter = TelegramDocsAdapter(runtime_context, client_factory=_factory)
    try:
        assert adapter.find(_target()).status == "skipped_unconfigured"
        assert calls == []
    finally:
        adapter.close()


def test_cache_first_hit_makes_zero_bot_requests(runtime_context: RuntimeContext) -> None:
    payload = _pdf_payload()
    _save_ready_settings(runtime_context, (TelegramTargetSpec(handle="docs_bot", kind="bot"),))
    incoming = runtime_context.paths.repo_root / "var" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    sha = hashlib.sha256(payload).hexdigest()
    cached_file = incoming / f"{sha[:16]}.pdf"
    cached_file.write_bytes(payload)
    TelegramCache(runtime_context.paths.repo_root).put_download(
        CachedDownload(
            normalized_identifier="doi:10.1000/test.1",
            sha256=sha,
            file_path=str(cached_file),
            ext=".pdf",
            size_bytes=len(payload),
            cached_at=2_000_000_000,
        )
    )

    def _boom(_settings: TelegramSettings) -> TelegramClientProtocol:
        msg = "Live client must not connect on cache hit"
        raise AssertionError(msg)

    adapter = TelegramDocsAdapter(runtime_context, client_factory=_boom)
    try:
        result = adapter.find(_target())
        assert result.status == "local_file"
        assert result.local_file is not None
        assert result.local_file.path == cached_file
        assert result.local_file.sha256 == sha
    finally:
        adapter.close()


def test_start_sent_once_for_bot_never_for_group_and_ignores_chatter(
    runtime_context: RuntimeContext,
) -> None:
    targets = (
        TelegramTargetSpec(handle="-1001234567890", kind="group"),
        TelegramTargetSpec(handle="docs_bot", kind="bot"),
    )
    _save_ready_settings(runtime_context, targets)
    clock = FakeClock()
    client = FakeTelegramClient(
        entities={
            "-1001234567890": FakeEntity(-1001234567890, None, is_bot=False, is_group=True),
            "docs_bot": FakeEntity(42, "docs_bot", is_bot=True, is_group=False),
        },
        handler=_group_then_bot_handler,
        fail_first_entity_lookup={"-1001234567890"},
    )
    adapter = TelegramDocsAdapter(
        runtime_context, client_factory=lambda _s: client, timing=_fast_timing(clock)
    )
    try:
        assert adapter.find(_target(doi="10.1000/one")).status == "local_file"
        assert client.dialogs_calls == 1
        assert adapter.find(_target(doi="10.1000/two")).status == "local_file"
    finally:
        adapter.close()

    group_sends = [rec.text for rec in client.sent if rec.handle == "-1001234567890"]
    bot_sends = [rec.text for rec in client.sent if rec.handle == "docs_bot"]
    assert "/start" not in group_sends
    assert bot_sends.count("/start") == 1
    state = TelegramCache(runtime_context.paths.repo_root).get_target_state("docs_bot")
    assert state is not None
    assert state.started_at is not None


def test_query_formats_progress_logs_and_secret_redaction(
    runtime_context: RuntimeContext,
) -> None:
    _save_ready_settings(runtime_context, (TelegramTargetSpec(handle="docs_bot", kind="bot"),))
    clock = FakeClock()
    client = FakeTelegramClient(
        entities={"docs_bot": FakeEntity(42, "docs_bot", is_bot=True)},
        handler=_epub_bot_handler,
        chunk_size=2500,
    )
    adapter = TelegramDocsAdapter(
        runtime_context, client_factory=lambda _s: client, timing=_fast_timing(clock)
    )
    try:
        r1 = adapter.find(_target(doi=None, isbn="978-0-13-468599-1", title="Effective Java"))
        r2 = adapter.find(_target(doi=None, isbn=None, title="Systems", authors=("Grace Hopper",)))
        r3 = adapter.find(_target(doi=None, isbn=None, title="Solo Title", authors=()))
        assert r1.status == "local_file"
        assert r2.status == "local_file"
        assert r3.status == "local_file"
    finally:
        adapter.close()

    queries = [rec.text for rec in client.sent if rec.text != "/start"]
    assert queries == ["9780134685991", "Systems Grace Hopper", "Solo Title"]
    raw_logs = "\n".join(
        log_file.read_text(encoding="utf-8")
        for log_file in runtime_context.paths.app_runtime_logs_dir.rglob("*.jsonl")
    )
    events = [json.loads(line) for line in raw_logs.splitlines() if line.strip()]
    progress = {
        ev["payload"]["percent"] for ev in events if ev.get("event") == "telegram_download_progress"
    }
    assert {25, 50, 75, 100}.issubset(progress)
    assert API_HASH_HEX not in raw_logs
    assert SESSION_VALUE not in raw_logs
    assert PHONE_VALUE not in raw_logs
    assert PHONE_VALUE.lstrip("+") not in raw_logs
