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

TEST_TOKEN: str = "pytest-telegram-token-987654"
API_ID_VALUE: int = 123456
API_HASH_VALUE: str = "0123456789abcdef0123456789abcdef"
PHONE_VALUE: str = "+5511998877665"
SESSION_VALUE: str = "1ApWapzMBu-super-secret-telethon-session"
TWOFA_PASSWORD: str = "super-secret-2fa-pass"


class _FakeAuthClient(TelegramAuthClientProtocol):
    def __init__(
        self,
        *,
        require_2fa: bool = False,
        valid_code: str = "12345",
        valid_password: str = TWOFA_PASSWORD,
        probe_outcome: TelegramProbeOutcome | None = None,
    ) -> None:
        self.require_2fa = require_2fa
        self.valid_code = valid_code
        self.valid_password = valid_password
        self.probe_outcome = probe_outcome or TelegramProbeOutcome(
            ok=True, status="ok", display_name="Docs Bot"
        )
        self.disconnected = 0
        self.authorized = False

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        self.disconnected += 1

    async def is_user_authorized(self) -> bool:
        return self.authorized

    async def send_code_request(self, phone: str) -> str:
        assert phone == PHONE_VALUE
        return "hash-abc-123"

    async def sign_in_code(self, phone: str, code: str, phone_code_hash: str) -> str:
        assert phone == PHONE_VALUE
        assert phone_code_hash == "hash-abc-123"
        if code != self.valid_code:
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
        return SESSION_VALUE if self.authorized else "temp-pending-session"

    async def probe_target(
        self, handle: str, kind: str, timeout_seconds: float
    ) -> TelegramProbeOutcome:
        _ = (handle, kind, timeout_seconds)
        return self.probe_outcome


@pytest.fixture
def web_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="web")
    with open_runtime(request) as context:
        yield context


def _headers(origin: str | None = None) -> dict[str, str]:
    base = {AUTH_HEADER_NAME: TEST_TOKEN}
    if origin is not None:
        base["Origin"] = origin
    return base


def _make_client(
    context: RuntimeContext,
    fake: _FakeAuthClient,
    clock_box: list[float] | None = None,
) -> TestClient:
    now_box = clock_box if clock_box is not None else [1000.0]
    manager = create_telegram_settings_manager(
        context,
        auth_client_factory=lambda _api_id, _api_hash, _session: fake,
        monotonic=lambda: now_box[0],
    )
    app = assemble_app(context, TEST_TOKEN, telegram_manager=manager)
    return TestClient(app, base_url="http://127.0.0.1:8765")


def _complete_login(client: TestClient, *, require_2fa: bool = False) -> dict[str, object]:
    sent = client.post(
        "/api/sources/telegram/login/send-code",
        json={"api_id": API_ID_VALUE, "api_hash": API_HASH_VALUE, "phone": PHONE_VALUE},
        headers=_headers(),
    )
    assert sent.status_code == 200
    step = client.post(
        "/api/sources/telegram/login/verify",
        json={"code": "12345"},
        headers=_headers(),
    )
    assert step.status_code == 200
    if not require_2fa:
        return dict(step.json())
    assert step.json()["status"] == "2fa_required"
    assert step.json()["attempts_remaining"] == 3
    done = client.post(
        "/api/sources/telegram/login/verify",
        json={"password": TWOFA_PASSWORD},
        headers=_headers(),
    )
    assert done.status_code == 200
    return dict(done.json())


def test_telegram_page_sections_csp_and_auth_guards(web_context: RuntimeContext) -> None:
    client = _make_client(web_context, _FakeAuthClient())
    page = client.get("/settings/sources/telegram")
    assert page.status_code == 200
    assert "default-src 'self'" in page.headers["Content-Security-Policy"]
    assert "onclick=" not in page.text
    assert 'href="#sources-telegram"' in page.text
    sections = [
        "1. Credentials",
        "2. Login",
        "3. Connection state",
        "4. Test connection",
        "5. Identifiers",
        "6. Save",
    ]
    positions = [page.text.index(label) for label in sections]
    assert positions == sorted(positions)
    assert client.get("/telegram_source.js").status_code == 200

    assert client.get("/api/sources/telegram/state").status_code == 403
    for path in (
        "/api/sources/telegram/login/send-code",
        "/api/sources/telegram/login/verify",
        "/api/sources/telegram/sign-out",
        "/api/sources/telegram/test",
        "/api/sources/telegram/save",
    ):
        assert client.post(path, json={}).status_code == 403
        assert (
            client.post(path, json={}, headers=_headers("https://evil.example")).status_code == 403
        )


def test_send_code_validation_and_409_concurrency(web_context: RuntimeContext) -> None:
    client = _make_client(web_context, _FakeAuthClient())
    bad = client.post(
        "/api/sources/telegram/login/send-code",
        json={"api_id": 12, "api_hash": API_HASH_VALUE, "phone": "bad-phone"},
        headers=_headers(),
    )
    assert bad.status_code == 422
    assert API_HASH_VALUE not in bad.text

    first = client.post(
        "/api/sources/telegram/login/send-code",
        json={"api_id": API_ID_VALUE, "api_hash": API_HASH_VALUE, "phone": PHONE_VALUE},
        headers=_headers(),
    )
    assert first.status_code == 200
    assert first.json()["expires_in_seconds"] == 300
    assert first.json()["attempts_remaining"] == 3
    assert PHONE_VALUE not in first.text
    assert API_HASH_VALUE not in first.text

    second = client.post(
        "/api/sources/telegram/login/send-code",
        json={"api_id": API_ID_VALUE, "api_hash": API_HASH_VALUE, "phone": PHONE_VALUE},
        headers=_headers(),
    )
    assert second.status_code == 409


def test_2fa_login_state_and_zero_secret_leaks(web_context: RuntimeContext) -> None:
    fake = _FakeAuthClient(require_2fa=True)
    client = _make_client(web_context, fake)
    done = _complete_login(client, require_2fa=True)
    assert done["status"] == "logged_in"
    assert str(done["session_fingerprint"]).startswith("sha256:")
    assert fake.disconnected >= 3

    state = client.get("/api/sources/telegram/state", headers=_headers())
    assert state.status_code == 200
    body = state.json()
    assert body["status"] == "logged_in"
    assert body["has_valid_session"] is True
    assert body["has_api_hash"] is True
    assert body["api_id"] == API_ID_VALUE
    assert str(body["session_fingerprint"]).startswith("sha256:")

    all_logs = "\n".join(
        log.read_text(encoding="utf-8")
        for log in web_context.paths.app_runtime_logs_dir.rglob("*.jsonl")
    )
    for secret in (
        API_HASH_VALUE,
        SESSION_VALUE,
        PHONE_VALUE,
        PHONE_VALUE.lstrip("+"),
        TWOFA_PASSWORD,
    ):
        assert secret not in all_logs
        assert secret not in state.text


def test_test_and_save_sync(web_context: RuntimeContext) -> None:
    client = _make_client(web_context, _FakeAuthClient())
    _complete_login(client)
    tested = client.post(
        "/api/sources/telegram/test",
        json={"targets": [{"handle": "@Docs_Bot/", "kind": "bot", "enabled": True}]},
        headers=_headers(),
    )
    assert tested.status_code == 200
    assert tested.json()["status"] == "ok"
    assert tested.json()["display_name"] == "Docs Bot"
    saved = client.post(
        "/api/sources/telegram/save",
        json={
            "enabled": True,
            "targets": [{"handle": "@Docs_Bot/", "kind": "bot", "enabled": True}],
            "supported_identifiers": ["doi", "isbn", "title"],
        },
        headers=_headers(),
    )
    assert saved.status_code == 200
    assert saved.json()["enabled"] is True
    cfg_text = web_context.paths.extended_sources_config_file.read_text(encoding="utf-8")
    assert "telegram_docs" in cfg_text
    assert "tg://docs_bot" in cfg_text


def test_signout_preserves_creds_and_disable_syncs(web_context: RuntimeContext) -> None:
    client = _make_client(web_context, _FakeAuthClient())
    _complete_login(client)
    assert (
        client.post(
            "/api/sources/telegram/save",
            json={
                "enabled": True,
                "targets": [{"handle": "docs_bot", "kind": "bot", "enabled": True}],
                "supported_identifiers": ["doi", "isbn", "title"],
            },
            headers=_headers(),
        ).status_code
        == 200
    )
    signed_out = client.post("/api/sources/telegram/sign-out", json={}, headers=_headers())
    assert signed_out.status_code == 200
    so_data = signed_out.json()
    assert so_data["status"] == "not_configured"
    assert so_data["has_valid_session"] is False
    assert so_data["api_id"] == API_ID_VALUE
    assert so_data["has_api_hash"] is True
    assert so_data["targets"][0]["handle"] == "docs_bot"
    disabled = client.post(
        "/api/sources/telegram/save",
        json={
            "enabled": False,
            "targets": [{"handle": "docs_bot", "kind": "bot", "enabled": True}],
            "supported_identifiers": ["doi", "isbn", "title"],
        },
        headers=_headers(),
    )
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False
