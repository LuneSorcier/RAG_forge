import asyncio
import io
import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import SecretStr

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.api import open_staging_guard
from m11_staging_guard.contracts import AcquisitionTarget, DestinationPolicy, DownloadLimits
from m12_extended_access.adapters.telegram_docs import TelegramDocsAdapter
from m12_extended_access.api import check_endpoints, requires_browser
from m12_extended_access.config_loading import load_sources_config
from m12_extended_access.contracts import TelegramApiError
from m12_extended_access.selftest.fake_telegram import FakeClock, FakeMessage, FakeTelegramClient
from m12_extended_access.selftest.fake_telethon_inner import (
    FakeTelethonInner,
    SessionTrackingAuthClient,
    build_acceptance_bot_client,
    fast_acceptance_timing,
    sample_acceptance_pdf,
)
from m12_extended_access.telegram.auth_client import TelethonAuthClient
from m12_extended_access.telegram.download import download_message_document
from m12_extended_access.telegram.lock import TelegramSessionLock
from m12_extended_access.telegram.manager import create_telegram_manager
from m12_extended_access.telegram.models import (
    Retryable,
    TelegramCredentials,
    TelegramSettings,
    TelegramTargetSpec,
)
from m12_extended_access.telegram.store import save_settings
from m12_extended_access.telegram_cli import TelegramCliDeps, run_telegram_cli

API_ID: int = 123456
API_HASH: str = "0123456789abcdef0123456789abcdef"
WRONG_HASH: str = "fedcba9876543210fedcba9876543210"
PHONE: str = "+5511998877665"
TWOFA_PASS: str = "accept-secret-2fa"
VALID_SESSION: str = "1AcceptSuperSecretTelethonSession"


def _make_auth(api_id: int, api_hash: str, session_str: str | None) -> TelethonAuthClient:
    _ = session_str
    inner = FakeTelethonInner(api_hash, valid_api_hash=API_HASH, valid_password=TWOFA_PASS)
    return SessionTrackingAuthClient(api_id, api_hash, VALID_SESSION, inner)


@pytest.fixture
def ctx(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        yield context


def _seed(root: Path, handles: tuple[str, ...] = ("docs_bot",), api_hash: str = API_HASH) -> None:
    creds = TelegramCredentials(api_id=API_ID, api_hash=SecretStr(api_hash), phone=PHONE)
    targets = tuple(TelegramTargetSpec(handle=h, kind="bot", enabled=True) for h in handles)
    save_settings(
        root,
        TelegramSettings(
            enabled=True,
            credentials=creds,
            session=SecretStr(VALID_SESSION),
            logged_in_at="2026-12-20T18:00:00Z",
            targets=targets,
        ),
    )


def _cli_send(
    root: Path, query: str, fake: FakeTelegramClient, clock: FakeClock
) -> tuple[int, str]:
    out = io.StringIO()
    deps = TelegramCliDeps(
        stdout=out,
        stderr=io.StringIO(),
        docs_client_factory=lambda _s: fake,
        timing=fast_acceptance_timing(clock),
    )
    return (run_telegram_cli(["send", query, "--root", str(root)], deps=deps), out.getvalue())


def test_acceptance_01_03_04_reject_hash_login_mask_and_probe(ctx: RuntimeContext) -> None:
    clock = [100.0]
    mgr = create_telegram_manager(ctx, auth_client_factory=_make_auth, monotonic=lambda: clock[0])
    with pytest.raises(TelegramApiError) as bad_err:
        asyncio.run(mgr.send_code(API_ID, WRONG_HASH, PHONE))
    assert (bad_err.value.status_code, bad_err.value.message) == (422, "api_id/api_hash rejected")
    assert "Traceback" not in bad_err.value.message
    _seed(ctx.paths.repo_root, api_hash=WRONG_HASH)
    r_bad = asyncio.run(mgr.test_connection([{"handle": "docs_bot", "kind": "bot"}]))
    assert (r_bad.ok, r_bad.status, "Traceback" not in r_bad.status) == (
        False,
        "api_id/api_hash rejected",
        True,
    )
    clock[0] += 20.0
    asyncio.run(mgr.send_code(API_ID, API_HASH, PHONE))
    assert asyncio.run(mgr.verify("12345", None))["status"] == "logged_in"
    snap = mgr.get_state()
    assert (snap.status, snap.masked_phone is not None) == ("logged_in", True)
    assert str(snap.session_fingerprint).startswith("sha256:")
    assert VALID_SESSION not in snap.model_dump_json()
    r_ok = asyncio.run(mgr.test_connection([{"handle": "docs_bot", "kind": "bot"}]))
    assert (r_ok.ok, r_ok.status, r_ok.display_name, r_ok.latency_ms >= 0) == (
        True,
        "ok",
        "Docs Bot",
        True,
    )
    clock[0] += 20.0
    r_bogus = asyncio.run(mgr.test_connection([{"handle": "bogus_bot", "kind": "bot"}]))
    assert (r_bogus.ok, r_bogus.status) == (False, "handle not found")


def test_acceptance_02_code_and_2fa_attempt_caps(ctx: RuntimeContext) -> None:
    def _factory(api_id: int, api_hash: str, session_str: str | None) -> TelethonAuthClient:
        _ = session_str
        inner = FakeTelethonInner(
            api_hash, valid_api_hash=API_HASH, valid_password=TWOFA_PASS, require_2fa=True
        )
        return SessionTrackingAuthClient(api_id, api_hash, VALID_SESSION, inner)

    mgr = create_telegram_manager(ctx, auth_client_factory=_factory)
    asyncio.run(mgr.send_code(API_ID, API_HASH, PHONE))
    for left, disc in ((2, False), (1, False), (0, True)):
        with pytest.raises(TelegramApiError) as err:
            asyncio.run(mgr.verify("00000", None))
        assert (err.value.status_code, err.value.field_errors[0][0]) == (422, "code")
        assert dict(err.value.extra) == {"attempts_remaining": left, "discarded": disc}
    with pytest.raises(TelegramApiError) as gone:
        asyncio.run(mgr.verify("12345", None))
    assert gone.value.status_code == 400
    asyncio.run(mgr.send_code(API_ID, API_HASH, PHONE))
    step = asyncio.run(mgr.verify("12345", None))
    assert (step["status"], step["attempts_remaining"]) == ("2fa_required", 3)
    for left, disc in ((2, False), (1, False), (0, True)):
        with pytest.raises(TelegramApiError) as err_2fa:
            asyncio.run(mgr.verify(None, "wrong-pass"))
        assert err_2fa.value.field_errors[0][0] == "password"
        assert dict(err_2fa.value.extra) == {"attempts_remaining": left, "discarded": disc}
    with pytest.raises(TelegramApiError) as gone_2fa:
        asyncio.run(mgr.verify(None, TWOFA_PASS))
    assert gone_2fa.value.status_code == 400


def test_acceptance_05_save_disables_legacy_and_health_passes(ctx: RuntimeContext) -> None:
    legacy = f"https{':'}{'//'}legacy.example"
    ctx.paths.extended_sources_config_file.write_text(
        'schema_version: "1.0"\nenabled: true\nrequest_delay_seconds:\n  min: 1.0\n  max: 2.0\n'
        "health_check_timeout_seconds: 10\nhuman_handoff_timeout_seconds: 60\n"
        'sources:\n  academic_portal:\n    enabled: true\n    adapter: "academic_portal"\n'
        f'    base_url: "{legacy}"\n    supported_identifiers:\n      - "doi"\n',
        encoding="utf-8",
    )
    _seed(ctx.paths.repo_root)
    mgr = create_telegram_manager(ctx, auth_client_factory=_make_auth)
    targets = [{"handle": "docs_bot", "kind": "bot", "enabled": True}]
    asyncio.run(
        mgr.save(enabled=True, targets=targets, supported_identifiers=["doi", "isbn", "title"])
    )
    cfg = load_sources_config(ctx)
    assert cfg is not None
    assert (cfg.enabled, cfg.sources["telegram_docs"].enabled) == (True, True)
    assert (cfg.sources["academic_portal"].enabled, list(ctx.paths.config_dir.glob("*.tmp"))) == (
        False,
        [],
    )
    assert not requires_browser(ctx)
    by_name = {r.source_name: r.status for r in check_endpoints(ctx)}
    assert by_name == {"academic_portal": "skipped_unconfigured", "telegram_docs": "healthy"}
    asyncio.run(
        mgr.save(enabled=False, targets=targets, supported_identifiers=["doi", "isbn", "title"])
    )
    cfg_off = load_sources_config(ctx)
    assert cfg_off is not None
    assert not cfg_off.enabled
    assert all(r.status == "skipped_unconfigured" for r in check_endpoints(ctx))


def test_acceptance_06_07_08_send_cache_local_spec_and_miss_failover(ctx: RuntimeContext) -> None:
    root = ctx.paths.repo_root
    _seed(root, ("docs_bot", "backup_bot"))
    clock, fake = FakeClock(), build_acceptance_bot_client()
    target = AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1038/nature12373"),
        source_kind="academic_paper",
        title="Nature 12373",
        doi="10.1038/nature12373",
    )
    adapter = TelegramDocsAdapter(
        ctx, client_factory=lambda _s: fake, timing=fast_acceptance_timing(clock)
    )
    try:
        res = adapter.find(target)
        assert res.local_file is not None
        assert (res.status, res.local_file.ext, res.local_file.path.parent) == (
            "local_file",
            ".pdf",
            root / "var" / "incoming",
        )
        limits = DownloadLimits(max_bytes=5_000_000, timeout_seconds=5.0, max_attempts=1)
        policy = DestinationPolicy(user_agent="RAG-Forge/1.0")
        with open_staging_guard(ctx, limits, policy, adapter) as guard, guard.acquire(target) as st:
            assert st.artifact is not None
            assert (st.status, st.artifact.sha256_hex) == ("staged", res.local_file.sha256)
    finally:
        adapter.close()
    sent_count = len(fake.sent)
    code_hit, out_hit = _cli_send(root, "10.1038/nature12373", fake, clock)
    assert (code_hit, "SHA256:" in out_hit, len(fake.sent)) == (0, True, sent_count)
    t0 = clock.monotonic()
    assert _cli_send(root, "10.9999/nonsense-xyz", fake, clock)[0] == 1
    assert (clock.monotonic() - t0) < 30.0
    assert {r.handle for r in fake.sent if r.text == "10.9999/nonsense-xyz"} == {
        "docs_bot",
        "backup_bot",
    }


async def _run_concurrent_409(ctx: RuntimeContext) -> None:
    entered, release = asyncio.Event(), asyncio.Event()

    def _gated(api_id: int, api_hash: str, session_str: str | None) -> TelethonAuthClient:
        _ = session_str
        inner = FakeTelethonInner(
            api_hash, valid_api_hash=API_HASH, valid_password=TWOFA_PASS, gate=(entered, release)
        )
        return SessionTrackingAuthClient(api_id, api_hash, VALID_SESSION, inner)

    mgr = create_telegram_manager(ctx, auth_client_factory=_gated)
    task1 = asyncio.create_task(mgr.send_code(API_ID, API_HASH, PHONE))
    await entered.wait()
    with pytest.raises(TelegramApiError) as conflict:
        await mgr.send_code(API_ID, API_HASH, PHONE)
    assert conflict.value.status_code == 409
    release.set()
    await task1
    with (
        TelegramSessionLock(ctx.paths.repo_root).acquire(),
        pytest.raises(TelegramApiError) as lock_err,
    ):
        await mgr.sign_out()
    assert lock_err.value.status_code == 409
    assert (await mgr.verify("12345", None))["status"] == "logged_in"
    await mgr.sign_out()


def test_acceptance_09_10_11_12_drop_signout_redaction_and_409(ctx: RuntimeContext) -> None:
    root = ctx.paths.repo_root
    _seed(root)
    pdf = sample_acceptance_pdf()
    msg = FakeMessage(
        msg_id=50, file_name="x.pdf", file_size=len(pdf), has_document=True, payload=pdf
    )
    with pytest.raises(Retryable):
        asyncio.run(
            download_message_document(
                ctx, build_acceptance_bot_client(ConnectionResetError("drop")), msg, "docs_bot"
            )
        )
    assert list((root / "var" / "incoming").glob("*.part")) == []
    assert list((root / "var" / "incoming").glob("*.pdf")) == []
    asyncio.run(_run_concurrent_409(ctx))
    adapter = TelegramDocsAdapter(ctx, client_factory=lambda _s: build_acceptance_bot_client())
    target = AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1038/nature12373"),
        source_kind="academic_paper",
        title="Test",
        doi="10.1038/nature12373",
    )
    try:
        assert adapter.find(target).status == "skipped_unconfigured"
    finally:
        adapter.close()
    combined = json.dumps(
        create_telegram_manager(ctx).get_state().model_dump(mode="json")
    ) + "\n".join(
        p.read_text(encoding="utf-8") for p in ctx.paths.app_runtime_logs_dir.rglob("*.jsonl")
    )
    for secret in (VALID_SESSION, API_HASH, WRONG_HASH, PHONE, PHONE.lstrip("+"), TWOFA_PASS):
        assert secret not in combined


@pytest.mark.live_telegram
@pytest.mark.skipif(
    os.environ.get("RAG_FORGE_LIVE_TELEGRAM") != "1",
    reason="Set RAG_FORGE_LIVE_TELEGRAM=1 to run live Telegram MTProto tests",
)
def test_live_telegram_smoke() -> None:
    deps = TelegramCliDeps(stdout=io.StringIO(), stderr=io.StringIO())
    assert run_telegram_cli(["whoami"], deps=deps) == 0
    assert run_telegram_cli(["test"], deps=deps) == 0
