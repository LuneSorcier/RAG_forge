import io
from pathlib import Path

import pytest
from pydantic import SecretStr

from m12_extended_access.contracts import TelegramProbeOutcome
from m12_extended_access.selftest.fake_telegram import (
    FakeAuthClient,
    FakeClock,
    FakeEntity,
    FakeMessage,
    FakeTelegramClient,
)
from m12_extended_access.telegram.exchange import ExchangeTiming
from m12_extended_access.telegram.lock import TelegramSessionLock
from m12_extended_access.telegram.models import (
    TelegramCredentials,
    TelegramSettings,
    TelegramTargetSpec,
)
from m12_extended_access.telegram.store import load_settings, save_settings
from m12_extended_access.telegram_cli import TelegramCliDeps, build_cli_target, run_telegram_cli

API_ID: int = 123456
API_HASH: str = "0123456789abcdef0123456789abcdef"
PHONE: str = "+5511998877665"
SESSION: str = "1CliSuperSecretSessionValue999"
TWOFA_PASS: str = "cli-super-secret-2fa"


def _pdf_bytes() -> bytes:
    return b"%PDF-1.7\n" + (b"X" * 10000)


def _fake_auth(
    *,
    authorized: bool = True,
    require_2fa: bool = True,
    probe: TelegramProbeOutcome | None = None,
) -> FakeAuthClient:
    probes = {"docs_bot": probe} if probe is not None else None
    client = FakeAuthClient(authorized=authorized, require_2fa=require_2fa, probes=probes)
    client.valid_password = TWOFA_PASS
    client.session_value = SESSION
    return client


@pytest.fixture
def cli_root(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    return tmp_path


def _seed(root: Path) -> None:
    creds = TelegramCredentials(api_id=API_ID, api_hash=SecretStr(API_HASH), phone=PHONE)
    target = TelegramTargetSpec(handle="docs_bot", kind="bot", enabled=True)
    save_settings(
        root,
        TelegramSettings(
            enabled=True,
            credentials=creds,
            session=SecretStr(SESSION),
            logged_in_at="2026-12-20T18:00:00Z",
            targets=(target,),
        ),
    )


def _fast_timing() -> ExchangeTiming:
    clock = FakeClock()
    return ExchangeTiming(
        query_reply_timeout_seconds=1.0,
        download_reply_timeout_seconds=1.0,
        poll_interval_seconds=0.1,
        start_pause_seconds=0.0,
        captcha_wait_seconds=0.0,
        min_target_interval_seconds=0.0,
        monotonic=clock.monotonic,
        sleeper=clock.sleep,
    )


def _docs_handler(client: FakeTelegramClient, handle: str, sent: FakeMessage) -> None:
    client.next_id += 1
    mid = client.next_id
    if sent.raw_text == "/start":
        client.push_reply(handle, FakeMessage(msg_id=mid, raw_text="Ready"))
    elif sent.raw_text == "10.1038/s41586-020-2649-2":
        data = _pdf_bytes()
        msg = FakeMessage(
            msg_id=mid,
            file_name="paper.pdf",
            file_size=len(data),
            has_document=True,
            payload=data,
        )
        client.push_reply(handle, msg)
    elif sent.raw_text == "Captcha Title":
        client.push_reply(handle, FakeMessage(msg_id=mid, raw_text="Please solve the captcha"))
    else:
        client.push_reply(handle, FakeMessage(msg_id=mid, raw_text="Nothing found"))


def _docs_client() -> FakeTelegramClient:
    return FakeTelegramClient(
        entities={"docs_bot": FakeEntity(entity_id=10, username="docs_bot", is_bot=True)},
        handler=_docs_handler,
    )


def _assert_no_secrets(root: Path, stdout_text: str, stderr_text: str) -> None:
    logs_dir = root / "app-runtime-logs"
    logs = (
        "\n".join(p.read_text(encoding="utf-8") for p in logs_dir.rglob("*.jsonl"))
        if logs_dir.exists()
        else ""
    )
    for secret in (API_HASH, SESSION, TWOFA_PASS, PHONE, PHONE.lstrip("+")):
        assert secret not in stdout_text
        assert secret not in stderr_text
        assert secret not in logs


def test_build_cli_target_autodetects_doi_isbn_and_title() -> None:
    doi_t = build_cli_target("doi:10.1038/s41586-020-2649-2")
    assert (doi_t.doi, doi_t.isbn) == ("10.1038/s41586-020-2649-2", None)
    isbn_t = build_cli_target("978-0-262-03384-8")
    assert (isbn_t.isbn, isbn_t.doi) == ("9780262033848", None)
    title_t = build_cli_target("Deep Learning Foundations")
    assert (title_t.doi, title_t.isbn, title_t.title) == (None, None, "Deep Learning Foundations")


def test_cli_login_prompts_2fa_saves_dpapi_and_leaks_zero_secrets(cli_root: Path) -> None:
    answers = iter([str(API_ID), PHONE, "@Docs_Bot/", "backup_bot", "12345"])
    secrets = iter([API_HASH, TWOFA_PASS])
    out, err = io.StringIO(), io.StringIO()
    fake = _fake_auth(authorized=False, require_2fa=True)
    deps = TelegramCliDeps(
        input_fn=lambda _p: next(answers),
        getpass_fn=lambda _p: next(secrets),
        stdout=out,
        stderr=err,
        auth_client_factory=lambda _id, _h, _s: fake,
    )
    assert run_telegram_cli(["login", "--root", str(cli_root)], deps=deps) == 0
    assert "sha256:" in out.getvalue()
    assert "docs_bot" in out.getvalue()
    saved = load_settings(cli_root)
    assert saved.session is not None
    assert saved.session.get_secret_value() == SESSION
    assert [t.handle for t in saved.targets] == ["docs_bot", "backup_bot"]
    cfg = (cli_root / "config" / "extended_sources_config.yaml").read_text(encoding="utf-8")
    assert "tg://docs_bot" in cfg
    _assert_no_secrets(cli_root, out.getvalue(), err.getvalue())


def _invoke(
    argv: list[str],
    *,
    auth: FakeAuthClient | None = None,
    docs: FakeTelegramClient | None = None,
) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    deps = TelegramCliDeps(
        stdout=out,
        stderr=err,
        auth_client_factory=(lambda _i, _h, _s: auth) if auth is not None else None,
        docs_client_factory=(lambda _s: docs) if docs is not None else None,
        timing=_fast_timing(),
    )
    return (run_telegram_cli(argv, deps=deps), out.getvalue(), err.getvalue())


def test_cli_whoami_valid_invalid_and_missing(cli_root: Path) -> None:
    root = str(cli_root)
    assert _invoke(["whoami", "--root", root], auth=_fake_auth())[0] == 1
    _seed(cli_root)
    valid_fake = _fake_auth(authorized=True)
    code_ok, out_ok, err_ok = _invoke(["whoami", "--root", root], auth=valid_fake)
    assert code_ok == 0
    assert (valid_fake.auth_checks, valid_fake.disconnected) == (1, 1)
    assert "sha256:" in out_ok
    assert "docs_bot" in out_ok
    _assert_no_secrets(cli_root, out_ok, err_ok)
    code_b, out_b, err_b = _invoke(["whoami", "--root", root], auth=_fake_auth(authorized=False))
    assert code_b == 1
    _assert_no_secrets(cli_root, out_b, err_b)


def test_cli_test_success_and_failure(cli_root: Path) -> None:
    _seed(cli_root)
    root = str(cli_root)
    ok_p = TelegramProbeOutcome(ok=True, status="ok", display_name="Docs Bot")
    code_ok, out_ok, _ = _invoke(["test", "--root", root], auth=_fake_auth(probe=ok_p))
    assert code_ok == 0
    assert "Docs Bot" in out_ok
    assert "ok" in out_ok
    bad_p = TelegramProbeOutcome(ok=False, status="bot never answered", display_name="Docs Bot")
    code_f, out_f, _ = _invoke(["test", "--root", root], auth=_fake_auth(probe=bad_p))
    assert code_f == 1
    assert "bot never answered" in out_f


def test_cli_send_downloads_and_reuses_cache(cli_root: Path) -> None:
    _seed(cli_root)
    fake_docs = _docs_client()
    cmd = ["send", "10.1038/s41586-020-2649-2", "--root", str(cli_root)]
    code_1, out_1, err_1 = _invoke(cmd, docs=fake_docs)
    assert code_1 == 0
    assert "SHA256:" in out_1
    assert str(len(_pdf_bytes())) in out_1
    assert (cli_root / "var" / "telegram_cache.db").is_file()
    sent_before = len(fake_docs.sent)
    code_2, out_2, _ = _invoke(cmd, docs=fake_docs)
    assert code_2 == 0
    assert len(fake_docs.sent) == sent_before
    _assert_no_secrets(cli_root, out_1 + out_2, err_1)


def test_cli_send_unconfigured_miss_challenge_and_lock(cli_root: Path) -> None:
    root = str(cli_root)
    assert _invoke(["send", "10.1038/s41586-020-2649-2", "--root", root])[0] == 1
    _seed(cli_root)
    for query in ("Not Found Title", "Captcha Title"):
        assert _invoke(["send", query, "--root", root], docs=_docs_client())[0] == 1
    with TelegramSessionLock(cli_root).acquire():
        c_s, _, err_s = _invoke(["send", "Locked Query", "--root", root], docs=_docs_client())
        c_w, _, err_w = _invoke(["whoami", "--root", root], auth=_fake_auth())
        c_t, _, err_t = _invoke(["test", "--root", root], auth=_fake_auth())
        assert (c_s, c_w, c_t) == (1, 1, 1)
        for msg in (err_s, err_w, err_t):
            assert "already active" in msg.lower()
