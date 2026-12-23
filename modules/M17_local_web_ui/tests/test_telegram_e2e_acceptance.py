import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import override

import httpx
import pytest
from fastapi.testclient import TestClient

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m15_pipeline.api import (
    TelegramAuthClientProtocol,
    TelegramProbeOutcome,
    create_telegram_settings_manager,
    run_command,
)
from m15_pipeline.contracts import (
    BuildCommand,
    BuildSummary,
    DoctorCommand,
    DoctorReport,
    OperatorDecision,
    OperatorNotice,
    OperatorPrompt,
    PipelineEvent,
)
from m17_web_ui.app import assemble_app
from m17_web_ui.contracts import AUTH_HEADER_NAME

TOKEN: str = "e2e-accept-token-123456"
API_ID: int = 123456
API_HASH: str = "0123456789abcdef0123456789abcdef"
PHONE: str = "+5511998877665"
SESSION: str = "1E2ESuperSecretSessionString"


class _E2EAuth(TelegramAuthClientProtocol):
    def __init__(self, gate: tuple[asyncio.Event, asyncio.Event] | None = None) -> None:
        self.authorized = False
        self.gate = gate

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        return None

    async def is_user_authorized(self) -> bool:
        return self.authorized

    async def send_code_request(self, phone: str) -> str:
        _ = phone
        if self.gate is not None:
            self.gate[0].set()
            await self.gate[1].wait()
        return "e2e-hash"

    async def sign_in_code(self, phone: str, code: str, phone_code_hash: str) -> str:
        _ = (phone, code, phone_code_hash)
        self.authorized = True
        return "ok"

    async def sign_in_password(self, password: str) -> str:
        _ = password
        self.authorized = True
        return "ok"

    def export_session(self) -> str:
        return SESSION if self.authorized else "e2e-temp"

    async def probe_target(
        self, handle: str, kind: str, timeout_seconds: float
    ) -> TelegramProbeOutcome:
        _ = (handle, kind, timeout_seconds)
        return TelegramProbeOutcome(ok=True, status="ok", display_name="Docs Bot")


def _null_sink(event: PipelineEvent) -> None:
    _ = event


class _SkipPrompt(OperatorPrompt):
    @override
    def ask(self, notice: OperatorNotice) -> OperatorDecision:
        _ = notice
        return OperatorDecision(action="skip")


@pytest.fixture
def e2e_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="web")) as context:
        yield context


def _hdrs() -> dict[str, str]:
    return {AUTH_HEADER_NAME: TOKEN}


def _make_e2e_client(context: RuntimeContext) -> TestClient:
    fake = _E2EAuth()
    manager = create_telegram_settings_manager(context, auth_client_factory=lambda _i, _h, _s: fake)
    return TestClient(
        assemble_app(context, TOKEN, telegram_manager=manager),
        base_url="http://127.0.0.1:8765",
    )


def _login_and_save(client: TestClient) -> tuple[str, str, str]:
    send_1 = client.post(
        "/api/sources/telegram/login/send-code",
        json={"api_id": API_ID, "api_hash": API_HASH, "phone": PHONE},
        headers=_hdrs(),
    )
    assert send_1.status_code == 200
    assert (
        client.post(
            "/api/sources/telegram/login/send-code",
            json={"api_id": API_ID, "api_hash": API_HASH, "phone": PHONE},
            headers=_hdrs(),
        ).status_code
        == 409
    )
    verify = client.post(
        "/api/sources/telegram/login/verify", json={"code": "12345"}, headers=_hdrs()
    )
    assert verify.status_code == 200
    saved = client.post(
        "/api/sources/telegram/save",
        json={
            "enabled": True,
            "targets": [{"handle": "docs_bot", "kind": "bot", "enabled": True}],
            "supported_identifiers": ["doi", "isbn", "title"],
        },
        headers=_hdrs(),
    )
    assert saved.status_code == 200
    return (send_1.text, verify.text, saved.text)


def test_e2e_save_disable_doctor_and_zero_secret_leaks(e2e_context: RuntimeContext) -> None:
    client = _make_e2e_client(e2e_context)
    send_txt, verify_txt, saved_txt = _login_and_save(client)
    doc_on = run_command(e2e_context, DoctorCommand(), _null_sink, _SkipPrompt())
    assert isinstance(doc_on, DoctorReport)
    assert all(item.ok for item in doc_on.checks if item.name == "browser")
    disabled = client.post(
        "/api/sources/telegram/save",
        json={
            "enabled": False,
            "targets": [{"handle": "docs_bot", "kind": "bot", "enabled": True}],
            "supported_identifiers": ["doi", "isbn", "title"],
        },
        headers=_hdrs(),
    )
    assert disabled.status_code == 200
    doc_off = run_command(e2e_context, DoctorCommand(), _null_sink, _SkipPrompt())
    assert isinstance(doc_off, DoctorReport)
    assert [item for item in doc_off.checks if item.name == "browser"] == []
    html = client.get("/settings/sources/telegram").text
    state_json = client.get("/api/sources/telegram/state", headers=_hdrs()).text
    logs = "\n".join(
        p.read_text(encoding="utf-8")
        for p in e2e_context.paths.app_runtime_logs_dir.rglob("*.jsonl")
    )
    combined = f"{html}\n{send_txt}\n{verify_txt}\n{saved_txt}\n{state_json}\n{logs}"
    for secret in (API_HASH, SESSION, PHONE, PHONE.lstrip("+")):
        assert secret not in combined


def test_e2e_sign_out_leaves_pipeline_clean(e2e_context: RuntimeContext) -> None:
    client = _make_e2e_client(e2e_context)
    _login_and_save(client)
    assert (
        client.post("/api/sources/telegram/sign-out", json={}, headers=_hdrs()).status_code == 200
    )
    result = run_command(
        e2e_context,
        BuildCommand(prompt="Offline Hybrid RAG", demo="standard"),
        _null_sink,
        _SkipPrompt(),
    )
    assert isinstance(result, BuildSummary)
    assert result.status == "completed"


def test_e2e_concurrent_http_login_requests_return_409(e2e_context: RuntimeContext) -> None:
    async def _run() -> list[int]:
        entered, release = asyncio.Event(), asyncio.Event()
        fake = _E2EAuth(gate=(entered, release))
        manager = create_telegram_settings_manager(
            e2e_context, auth_client_factory=lambda _i, _h, _s: fake
        )
        app = assemble_app(e2e_context, TOKEN, telegram_manager=manager)
        transport = httpx.ASGITransport(app=app)
        body = {"api_id": API_ID, "api_hash": API_HASH, "phone": PHONE}
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8765"
        ) as async_client:
            first = asyncio.create_task(
                async_client.post(
                    "/api/sources/telegram/login/send-code", json=body, headers=_hdrs()
                )
            )
            await entered.wait()
            second = await async_client.post(
                "/api/sources/telegram/login/send-code", json=body, headers=_hdrs()
            )
            release.set()
            resp1 = await first
            return [resp1.status_code, second.status_code]

    assert sorted(asyncio.run(_run())) == [200, 409]
