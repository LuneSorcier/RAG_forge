import hashlib
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m12_extended_access.config_loading import (
    load_selector_mapping,
    load_sources_config,
    lookup_adapter,
)
from m12_extended_access.contracts import ExtendedSourceEntry
from m12_extended_access.selftest.checks_setup import count_web_addresses
from m12_extended_access.telegram import dpapi, models, store
from m12_extended_access.telegram.cache import CachedDownload, TelegramCache
from m12_extended_access.telegram.config_writer import sync_extended_sources_config
from m12_extended_access.telegram.lock import TelegramSessionLock

SAMPLE_HASH: str = "0123456789abcdef0123456789abcdef"
SAMPLE_PHONE: str = "+5511998877665"
SAMPLE_SESSION: str = "1BVtsOHwBu-sample-session-payload-xyz987"
SAMPLE_BASE_TIME: int = 1_700_000_000
SEVEN_DAYS_SECONDS: int = 604800
ARABIC_DIGITS: str = "\u0661\u0662\u0663\u0664\u0665\u0666\u0667"


def _sample_settings(*, enabled: bool = True) -> models.TelegramSettings:
    creds = models.TelegramCredentials(
        api_id=1234567, api_hash=SecretStr(SAMPLE_HASH), phone=SAMPLE_PHONE
    )
    targets = (
        models.TelegramTargetSpec(handle="@PrimaryDocBot", kind="bot"),
        models.TelegramTargetSpec(handle="t.me/BackupDocBot/", kind="bot"),
    )
    return models.TelegramSettings(
        enabled=enabled,
        credentials=creds,
        session=SecretStr(SAMPLE_SESSION),
        logged_in_at="2026-12-20T12:00:00Z",
        targets=targets,
    )


def test_dpapi_roundtrip_and_rejects_corrupt_or_plaintext() -> None:
    protected = dpapi.protect_secret(SAMPLE_SESSION)
    assert protected.startswith("dpapi:")
    assert SAMPLE_SESSION not in protected
    assert dpapi.unprotect_secret(protected) == SAMPLE_SESSION
    assert dpapi.unprotect_secret(dpapi.protect_secret("")) == ""
    for corrupt in (SAMPLE_SESSION, "dpapi:", "dpapi:not-valid-base64!!!", "dpapi:AAAA"):
        with pytest.raises(models.TelegramSourceError):
            dpapi.unprotect_secret(corrupt)


def test_acl_restricts_file_to_current_user(tmp_path: Path) -> None:
    target = tmp_path / "protected.json"
    target.write_text("{}", encoding="utf-8")
    dpapi.restrict_path_to_current_user(target)
    assert dpapi.current_user_sid().startswith("S-1-")
    icacls_exe = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "icacls.exe"
    proc = subprocess.run(
        [str(icacls_exe), str(target)], capture_output=True, text=True, check=True
    )
    assert "(I)" not in proc.stdout
    assert ":(F)" in proc.stdout


def test_credentials_and_target_handle_validation() -> None:
    https = "https" + "://"
    for raw in ("@SampleBot", "tg://SampleBot/", f"{https}t.me/SampleBot/"):
        assert models.normalize_target_handle(raw) == "samplebot"
    assert models.normalize_target_handle("tg://resolve?domain=SampleBot") == "samplebot"
    assert models.normalize_target_handle("-1001234567890", kind="group") == "-1001234567890"
    assert models.normalize_target_handle("tg://-1001234567890", kind="group") == "-1001234567890"
    bad_handles = (
        "",
        "   ",
        "@@double",
        f"{https}evil.test/bot",
        f"{https}t.me//samplebot",
        f"{https}t.me/samplebot?start=1",
        f"{https}user:pass@t.me/samplebot",
        "ftp://t.me/bot",
        "bot/x",
        "-1001234567890",
    )
    for bad in bad_handles:
        with pytest.raises(ValueError, match=r".+"):
            models.normalize_target_handle(bad)
    with pytest.raises(ValueError, match=r".+"):
        models.normalize_target_handle(f"-{ARABIC_DIGITS}", kind="group")
    for bad_id in (True, 9999, 10_000_000_000, "12345"):
        with pytest.raises(ValidationError):
            models.TelegramCredentials.model_validate(
                {"api_id": bad_id, "api_hash": SAMPLE_HASH, "phone": SAMPLE_PHONE}
            )
    for bad_phone in ("5511998877665", "+0123456789", f"+55{ARABIC_DIGITS}"):
        with pytest.raises(ValidationError):
            models.TelegramCredentials(
                api_id=123456, api_hash=SecretStr(SAMPLE_HASH), phone=bad_phone
            )


def test_mask_phone_and_session_fingerprint_hide_raw_values() -> None:
    masked = models.mask_phone(SAMPLE_PHONE)
    assert masked.startswith("+55")
    assert masked.endswith("65")
    assert "*" in masked
    assert SAMPLE_PHONE not in masked
    digest = hashlib.sha256(SAMPLE_SESSION.encode("utf-8")).hexdigest()[:12]
    fingerprint = models.session_fingerprint(SecretStr(SAMPLE_SESSION))
    assert fingerprint == f"sha256:{digest}"
    assert SAMPLE_SESSION[:8] not in fingerprint


def test_store_roundtrip_and_redaction(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    secrets_env = tmp_path / "config" / "secrets.env"
    secrets_env.write_text("RAG_FORGE_LLM_API_KEY=keep-me\n", encoding="utf-8")
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        saved_path = store.save_settings(tmp_path, _sample_settings(), context=ctx)
        raw_disk = saved_path.read_text(encoding="utf-8")
        assert SAMPLE_HASH not in raw_disk
        assert SAMPLE_SESSION not in raw_disk
        payload = json.loads(raw_disk)
        assert payload["credentials"]["api_hash"].startswith("dpapi:")
        assert payload["session"].startswith("dpapi:")
        loaded = store.load_settings(tmp_path, context=ctx)
        assert loaded.credentials is not None
        assert loaded.session is not None
        assert loaded.credentials.api_hash.get_secret_value() == SAMPLE_HASH
        assert loaded.session.get_secret_value() == SAMPLE_SESSION
        ctx.logger.event(
            "M12", "INFO", "probe", {"msg": f"{SAMPLE_HASH} {SAMPLE_SESSION} {SAMPLE_PHONE}"}
        )
        log_text = ctx.logger.log_file.read_text(encoding="utf-8")
        assert SAMPLE_HASH not in log_text
        assert SAMPLE_SESSION not in log_text
        assert SAMPLE_PHONE not in log_text
    assert secrets_env.read_text(encoding="utf-8") == "RAG_FORGE_LLM_API_KEY=keep-me\n"


def test_store_sign_out_and_corrupt_rejection(tmp_path: Path) -> None:
    store.save_settings(tmp_path, _sample_settings())
    signed_out = store.sign_out(tmp_path)
    assert (signed_out.session, signed_out.logged_in_at) == (None, None)
    assert signed_out.credentials is not None
    assert len(signed_out.targets) == 2
    target = store.settings_file_path(tmp_path)
    target.write_text("{broken-json", encoding="utf-8")
    with pytest.raises(models.TelegramSourceError):
        store.load_settings(tmp_path)
    target.write_text(json.dumps({"session": "plaintext"}), encoding="utf-8")
    with pytest.raises(models.TelegramSourceError):
        store.load_settings(tmp_path)


def test_lock_thread_and_instance_contention_and_exception_release(tmp_path: Path) -> None:
    guard = TelegramSessionLock(tmp_path)
    other = TelegramSessionLock(tmp_path)
    entered = threading.Event()
    release = threading.Event()

    def holder() -> None:
        with guard.acquire():
            entered.set()
            release.wait(timeout=5.0)

    worker = threading.Thread(target=holder)
    worker.start()
    assert entered.wait(timeout=5.0)
    try:
        with pytest.raises(models.Retryable), guard.acquire():
            pass
        with pytest.raises(models.Retryable), other.acquire():
            pass
    finally:
        release.set()
        worker.join(timeout=5.0)
    with pytest.raises(RuntimeError, match="boom"), guard.acquire():
        raise RuntimeError("boom")
    with other.acquire():
        pass


def test_lock_process_contention(tmp_path: Path) -> None:
    guard = TelegramSessionLock(tmp_path)
    child_code = (
        "import sys; from pathlib import Path; from filelock import FileLock; "
        "lock = FileLock(Path(sys.argv[1]), timeout=0); lock.acquire(); "
        "print('LOCKED', flush=True); sys.stdin.readline(); lock.release()"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", child_code, str(tmp_path / "var" / "telegram.lock")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None
        assert proc.stdout.readline().strip() == "LOCKED"
        with pytest.raises(models.Retryable), guard.acquire():
            pass
    finally:
        if proc.stdin is not None:
            proc.stdin.write("done\n")
            proc.stdin.flush()
        proc.wait(timeout=5.0)


def test_cache_ttl_eviction_and_separate_target_state_table(tmp_path: Path) -> None:
    cache = TelegramCache(tmp_path)
    assert cache.table_names() == frozenset({"download_cache", "target_state"})
    pdf_file = tmp_path / "var" / "incoming" / "paper.pdf"
    pdf_file.parent.mkdir(parents=True, exist_ok=True)
    pdf_file.write_bytes(b"%PDF-1.4 sample")
    record = CachedDownload(
        normalized_identifier="doi:10.1000/test",
        sha256="a" * 64,
        file_path=str(pdf_file),
        ext=".pdf",
        size_bytes=pdf_file.stat().st_size,
        cached_at=SAMPLE_BASE_TIME,
    )
    cache.put_download(record)
    at_limit = SAMPLE_BASE_TIME + SEVEN_DAYS_SECONDS
    assert cache.get_download("doi:10.1000/test", now=at_limit) == record
    assert cache.get_download("doi:10.1000/test", now=at_limit + 1) is None
    cache.put_download(record)
    pdf_file.write_bytes(b"corrupted-different-size")
    assert cache.get_download("doi:10.1000/test", now=SAMPLE_BASE_TIME + 10) is None
    cache.put_download(record)
    pdf_file.unlink()
    assert cache.get_download("doi:10.1000/test", now=SAMPLE_BASE_TIME + 10) is None
    cache.record_target_started("primarydocbot", "bot", now=SAMPLE_BASE_TIME)
    cache.record_target_error("primarydocbot", "bot", now=SAMPLE_BASE_TIME + 50)
    state = cache.get_target_state("primarydocbot")
    assert state is not None
    assert (state.target_kind, state.started_at, state.last_error_at) == (
        "bot",
        SAMPLE_BASE_TIME,
        SAMPLE_BASE_TIME + 50,
    )


def test_config_writer_disables_legacy_keeps_mirrors_and_validates(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    shipped = Path(__file__).resolve().parents[3] / "config"
    (config_dir / "selectors.yaml").write_text(
        (shipped / "selectors.yaml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (config_dir / "selectors.local.yaml").write_text(
        "adapters:\n  custom_site:\n    download_link: a.pdf\n", encoding="utf-8"
    )
    (config_dir / "extended_sources_config.yaml").write_text(
        (shipped / "extended_sources_config.example.yaml")
        .read_text(encoding="utf-8")
        .replace("enabled: false", "enabled: true"),
        encoding="utf-8",
    )
    mirrors_file = config_dir / "extended_sources_mirrors.txt"
    mirrors_file.write_text("", encoding="utf-8")
    with pytest.raises(models.Unconfigured):
        sync_extended_sources_config(tmp_path, models.TelegramSettings(enabled=True, targets=()))
    sync_extended_sources_config(tmp_path, _sample_settings(enabled=True))
    assert mirrors_file.read_text(encoding="utf-8") == ""
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        parsed = load_sources_config(ctx)
        assert parsed is not None
        entry = parsed.sources["telegram_docs"]
        assert isinstance(entry, ExtendedSourceEntry)
        assert (entry.enabled, entry.adapter, entry.base_url, entry.best_effort) == (
            True,
            "telegram_docs",
            "tg://primarydocbot",
            True,
        )
        assert entry.fallback_urls == ("tg://backupdocbot",)
        assert not parsed.sources["academic_portal"].enabled
        assert not parsed.sources["aggregated_library"].enabled
        assert lookup_adapter(load_selector_mapping(ctx), "custom_site").selectors is not None
    assert "telegram_docs: {}" in (config_dir / "selectors.local.yaml").read_text(encoding="utf-8")
    pkg_dir = Path(__file__).resolve().parents[1] / "src" / "m12_extended_access"
    assert count_web_addresses(pkg_dir) == 0
