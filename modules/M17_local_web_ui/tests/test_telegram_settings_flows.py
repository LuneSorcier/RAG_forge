from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m15_pipeline.api import (
    TelegramAuthClientProtocol,
    TelegramProbeOutcome,
    create_telegram_settings_manager,
)
from m17_web_ui.app import assemble_app
from m17_web_ui.contracts import AUTH_HEADER_NAME

TOKEN: str = "pytest-telegram-flows-token"
API_ID: int = 234567
API_HASH: str = "abcdef0123456789abcdef0123456789"
PHONE: str = "+15551234567"


class _FlowAuthClient(TelegramAuthClientProtocol):
    def __init__(
        self,
        *,
        require_2fa: bool = False,
        probe_outcome: TelegramProbeOutcome | None = None,
    ) -> None:
        self.require_2fa = require_2fa
        self.probe_outcome = probe_outcome or TelegramProbeOutcome(
            ok=True, status="ok", display_name="Lib Bot"
        )
        self.authorized = False
        self.disconnected = 0

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        self.disconnected += 1

    async def is_user_authorized(self) -> bool:
        return self.authorized

    async def send_code_request(self, phone: str) -> str:
        _ = phone
        return "code-hash-flow"

    async def sign_in_code(self, phone: str, code: str, phone_code_hash: str) -> str:
        _ = (phone, phone_code_hash)
        if code != "54321":
            return "invalid_code"
        if self.require_2fa:
            return "2fa_required"
        self.authorized = True
        return "ok"

    async def sign_in_password(self, password: str) -> str:
        if password != "correct-2fa":
            return "invalid_password"
        self.authorized = True
        return "ok"

    def export_session(self) -> str:
        return "1FlowSessionStringValue" if self.authorized else "pending-flow-session"

    async def probe_target(
        self, handle: str, kind: str, timeout_seconds: float
    ) -> TelegramProbeOutcome:
        _ = (handle, kind, timeout_seconds)
        return self.probe_outcome


@pytest.fixture
def flow_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="web")) as context:
        yield context


def _hdrs() -> dict[str, str]:
    return {AUTH_HEADER_NAME: TOKEN}


def _client(context: RuntimeContext, fake: _FlowAuthClient, clock_box: list[float]) -> TestClient:
    manager = create_telegram_settings_manager(
        context,
        auth_client_factory=lambda _api_id, _api_hash, _session: fake,
        monotonic=lambda: clock_box[0],
    )
    return TestClient(
        assemble_app(context, TOKEN, telegram_manager=manager),
        base_url="http://127.0.0.1:8765",
    )


def _send_code(client: TestClient) -> None:
    resp = client.post(
        "/api/sources/telegram/login/send-code",
        json={"api_id": API_ID, "api_hash": API_HASH, "phone": PHONE},
        headers=_hdrs(),
    )
    assert resp.status_code == 200


def test_code_attempt_cap_discards_pending_login(flow_context: RuntimeContext) -> None:
    client = _client(flow_context, _FlowAuthClient(), [100.0])
    _send_code(client)
    for expected_left, expected_discarded in ((2, False), (1, False), (0, True)):
        resp = client.post(
            "/api/sources/telegram/login/verify", json={"code": "00000"}, headers=_hdrs()
        )
        assert resp.status_code == 422
        assert resp.json()["attempts_remaining"] == expected_left
        assert resp.json()["discarded"] is expected_discarded
    stale = client.post(
        "/api/sources/telegram/login/verify", json={"code": "54321"}, headers=_hdrs()
    )
    assert stale.status_code == 400
    _send_code(client)


def test_twofa_attempt_cap_is_separate_and_discards_pending_login(
    flow_context: RuntimeContext,
) -> None:
    client = _client(flow_context, _FlowAuthClient(require_2fa=True), [100.0])
    _send_code(client)
    assert (
        client.post(
            "/api/sources/telegram/login/verify", json={"code": "11111"}, headers=_hdrs()
        ).status_code
        == 422
    )
    stage = client.post(
        "/api/sources/telegram/login/verify", json={"code": "54321"}, headers=_hdrs()
    )
    assert stage.status_code == 200
    assert stage.json()["status"] == "2fa_required"
    assert stage.json()["attempts_remaining"] == 3
    for expected_left, expected_discarded in ((2, False), (1, False), (0, True)):
        resp = client.post(
            "/api/sources/telegram/login/verify", json={"password": "wrong"}, headers=_hdrs()
        )
        assert resp.status_code == 422
        assert resp.json()["attempts_remaining"] == expected_left
        assert resp.json()["discarded"] is expected_discarded
    assert (
        client.post(
            "/api/sources/telegram/login/verify",
            json={"password": "correct-2fa"},
            headers=_hdrs(),
        ).status_code
        == 400
    )


def test_pending_login_expires_after_300_seconds(flow_context: RuntimeContext) -> None:
    clock = [500.0]
    client = _client(flow_context, _FlowAuthClient(), clock)
    _send_code(client)
    clock[0] = 801.0
    expired = client.post(
        "/api/sources/telegram/login/verify", json={"code": "54321"}, headers=_hdrs()
    )
    assert expired.status_code == 400
    _send_code(client)


@pytest.mark.parametrize(
    ("outcome", "expected_status"),
    [
        (
            TelegramProbeOutcome(ok=False, status="api_id/api_hash rejected"),
            "api_id/api_hash rejected",
        ),
        (TelegramProbeOutcome(ok=False, status="session invalid"), "session invalid"),
        (TelegramProbeOutcome(ok=False, status="handle not found"), "handle not found"),
        (TelegramProbeOutcome(ok=False, status="bot never answered"), "bot never answered"),
        (
            TelegramProbeOutcome(ok=False, status="flood-waited, retry in 12s"),
            "flood-waited, retry in 12s",
        ),
        (TelegramProbeOutcome(ok=True, status="ok", display_name="Docs Bot"), "ok"),
    ],
)
def test_test_endpoint_statuses_and_cooldown(
    flow_context: RuntimeContext,
    outcome: TelegramProbeOutcome,
    expected_status: str,
) -> None:
    clock = [1000.0]
    fake = _FlowAuthClient(probe_outcome=outcome)
    client = _client(flow_context, fake, clock)
    _send_code(client)
    assert (
        client.post(
            "/api/sources/telegram/login/verify", json={"code": "54321"}, headers=_hdrs()
        ).status_code
        == 200
    )
    before_disc = fake.disconnected
    tested = client.post(
        "/api/sources/telegram/test",
        json={"targets": [{"handle": "docs_bot", "kind": "bot", "enabled": True}]},
        headers=_hdrs(),
    )
    assert tested.status_code == 200
    assert tested.json()["status"] == expected_status
    assert fake.disconnected == before_disc + 1
    assert (
        client.post(
            "/api/sources/telegram/test",
            json={"targets": [{"handle": "docs_bot", "kind": "bot", "enabled": True}]},
            headers=_hdrs(),
        ).status_code
        == 429
    )
    clock[0] += 16.0
    retry = client.post(
        "/api/sources/telegram/test",
        json={"targets": [{"handle": "docs_bot", "kind": "bot", "enabled": True}]},
        headers=_hdrs(),
    )
    assert retry.status_code == 200


def test_save_requires_valid_session_when_enabling(flow_context: RuntimeContext) -> None:
    client = _client(flow_context, _FlowAuthClient(), [100.0])
    blocked = client.post(
        "/api/sources/telegram/save",
        json={
            "enabled": True,
            "targets": [{"handle": "docs_bot", "kind": "bot", "enabled": True}],
            "supported_identifiers": ["doi", "isbn", "title"],
        },
        headers=_hdrs(),
    )
    assert blocked.status_code == 400
    disabled = client.post(
        "/api/sources/telegram/save",
        json={
            "enabled": False,
            "targets": [],
            "supported_identifiers": ["doi"],
        },
        headers=_hdrs(),
    )
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False
