from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import SecretStr

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.contracts import AcquisitionTarget
from m12_extended_access.adapters.telegram_docs import TelegramAdapterTiming, TelegramDocsAdapter
from m12_extended_access.selftest.fake_telegram import (
    FakeButton,
    FakeClock,
    FakeEntity,
    FakeMessage,
    FakeTelegramClient,
)
from m12_extended_access.telegram.models import (
    TelegramCredentials,
    TelegramSettings,
    TelegramTargetSpec,
)
from m12_extended_access.telegram.ranking import parse_numbered_options
from m12_extended_access.telegram.store import save_settings

API_HASH_HEX: str = "0123456789abcdef0123456789abcdef"
PHONE_VALUE: str = "+5511998877665"
SESSION_VALUE: str = "1ApWapzMBu-mock-telethon-session-token-xyz"
RANK_LISTING: str = (
    "1. Old Edition 2015 [pdf, 2 MB]\n"
    "2. Modern Research 2023 [mobi, 2 MB]\n"
    "3. Modern Research 2023 [pdf, 2.5 MB]\n"
)


def _pdf_payload() -> bytes:
    return b"%PDF-1.7\n" + (b"A" * 10_000) + b"\n%%EOF\n"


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


def _target(doi: str, year: int | None = 2022) -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId(f"doi:{doi}"),
        source_kind="academic_paper",
        title="Modern Research",
        authors=("Ada Lovelace",),
        publication_year=year,
        doi=doi,
    )


def _rank_handler(client: FakeTelegramClient, handle: str, sent_msg: FakeMessage) -> None:
    if sent_msg.raw_text == "/start":
        return
    if sent_msg.reply_to_msg_id is None:
        client.push_reply(handle, FakeMessage(msg_id=sent_msg.msg_id + 1, raw_text=RANK_LISTING))
        return
    payload = _pdf_payload()
    client.push_reply(
        handle,
        FakeMessage(
            msg_id=sent_msg.msg_id + 1,
            file_name="chosen.pdf",
            mime_type="application/pdf",
            file_size=len(payload),
            has_document=True,
            payload=payload,
        ),
    )


def _push_pdf_reply(client: FakeTelegramClient, handle: str, msg_id: int) -> None:
    payload = _pdf_payload()
    doc = FakeMessage(
        msg_id=msg_id,
        file_name="paper.pdf",
        mime_type="application/pdf",
        file_size=len(payload),
        has_document=True,
        payload=payload,
    )
    client.push_reply(handle, doc)


def _build_captcha_and_button_client(
    pdf_buttons: list[FakeButton],
) -> FakeTelegramClient:
    def _handle(client: FakeTelegramClient, handle: str, sent_msg: FakeMessage) -> None:
        if sent_msg.raw_text == "/start":
            return
        if handle == "captcha_bot":
            msg = FakeMessage(msg_id=sent_msg.msg_id + 1, raw_text="Please solve captcha check")
            client.push_reply(handle, msg)
            return
        results_id = sent_msg.msg_id + 1
        url_btn = FakeButton(text="Visit [pdf]", url="tg://external")
        epub_btn = FakeButton(text="Paper [epub, 1 MB]")
        pdf_btn = FakeButton(
            text="Paper [pdf, 1 MB]",
            on_click=lambda: _push_pdf_reply(client, handle, results_id + 1),
        )
        pdf_buttons.append(pdf_btn)
        client.push_reply(
            handle,
            FakeMessage(
                msg_id=results_id, raw_text="Choose:", buttons=((url_btn, epub_btn), (pdf_btn,))
            ),
        )

    return FakeTelegramClient(
        entities={
            "captcha_bot": FakeEntity(1, "captcha_bot", is_bot=True),
            "btn_bot": FakeEntity(2, "btn_bot", is_bot=True),
        },
        handler=_handle,
    )


def _bad_document_responses() -> list[FakeMessage]:
    payload = _pdf_payload()
    return [
        FakeMessage(
            msg_id=201,
            file_name="tiny.pdf",
            file_size=500,
            has_document=True,
            payload=b"%PDF-" * 100,
        ),
        FakeMessage(
            msg_id=202,
            file_name="fake.pdf",
            file_size=10_000,
            has_document=True,
            payload=b"<html>nope</html>" + b"X" * 10_000,
        ),
        FakeMessage(
            msg_id=203,
            file_name="huge.pdf",
            file_size=262144000,
            has_document=True,
            payload=payload,
        ),
        FakeMessage(
            msg_id=204, file_name="bad.exe", file_size=10_000, has_document=True, payload=payload
        ),
        FakeMessage(
            msg_id=205,
            file_name="mid.pdf",
            file_size=len(payload),
            has_document=True,
            payload=payload,
        ),
    ]


def test_numbered_list_ranking_and_reply_to_selection(runtime_context: RuntimeContext) -> None:
    _save_settings(runtime_context, (TelegramTargetSpec(handle="rank_bot", kind="bot"),))
    clock = FakeClock()
    assert parse_numbered_options(RANK_LISTING, 2022)[0].choice == "3"
    assert parse_numbered_options(RANK_LISTING, None)[0].choice == "1"
    client = FakeTelegramClient(
        entities={"rank_bot": FakeEntity(10, "rank_bot", is_bot=True)},
        handler=_rank_handler,
    )
    adapter = TelegramDocsAdapter(
        runtime_context, client_factory=lambda _s: client, timing=_timing(clock)
    )
    try:
        assert adapter.find(_target("10.1000/rank", year=2022)).status == "local_file"
    finally:
        adapter.close()
    selections = [rec for rec in client.sent if rec.reply_to is not None]
    assert len(selections) == 1
    assert selections[0].text == "3"


def test_inline_buttons_and_captcha_retry_failover(runtime_context: RuntimeContext) -> None:
    targets = (
        TelegramTargetSpec(handle="captcha_bot", kind="bot"),
        TelegramTargetSpec(handle="btn_bot", kind="bot"),
    )
    _save_settings(runtime_context, targets)
    clock = FakeClock()
    pdf_buttons: list[FakeButton] = []
    client = _build_captcha_and_button_client(pdf_buttons)
    adapter = TelegramDocsAdapter(
        runtime_context, client_factory=lambda _s: client, timing=_timing(clock)
    )
    try:
        assert adapter.find(_target("10.1000/btn", year=None)).status == "local_file"
    finally:
        adapter.close()
    captcha_sends = [
        r.text for r in client.sent if r.handle == "captcha_bot" and r.text != "/start"
    ]
    assert len(captcha_sends) == 2
    assert 10.0 in clock.sleeps
    assert pdf_buttons[0].clicked == 1


def test_download_guardrails_floor_cap_magic_and_partial_cleanup(
    runtime_context: RuntimeContext,
) -> None:
    _save_settings(runtime_context, (TelegramTargetSpec(handle="bad_bot", kind="bot"),))
    clock = FakeClock()
    responses = _bad_document_responses()
    cursor = [0]

    def _handle(client: FakeTelegramClient, handle: str, sent_msg: FakeMessage) -> None:
        if sent_msg.raw_text == "/start":
            return
        reply = responses[cursor[0]]
        cursor[0] += 1
        reply.msg_id = sent_msg.msg_id + 1
        client.abort_download_error = OSError("reset") if reply.file_name == "mid.pdf" else None
        client.push_reply(handle, reply)

    client = FakeTelegramClient(
        entities={"bad_bot": FakeEntity(3, "bad_bot", is_bot=True)}, handler=_handle
    )
    adapter = TelegramDocsAdapter(
        runtime_context, client_factory=lambda _s: client, timing=_timing(clock)
    )
    try:
        for num in range(len(responses)):
            assert adapter.find(_target(f"10.1000/bad.{num}")).status == "unavailable"
    finally:
        adapter.close()
    incoming = runtime_context.paths.repo_root / "var" / "incoming"
    assert (list(incoming.glob("*.part")) if incoming.is_dir() else []) == []
    assert client.stream_closed >= 1
