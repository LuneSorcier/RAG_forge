from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from pydantic import SecretStr

from m02_runtime.api import RuntimeContext
from m12_extended_access.contracts import (
    MODULE_ID,
    SupportedIdentifier,
    TelegramApiError,
    TelegramAuthClientFactory,
    TelegramAuthClientProtocol,
    TelegramProbeOutcome,
    TelegramStateSnapshot,
)
from m12_extended_access.telegram.auth_client import create_telethon_auth_client
from m12_extended_access.telegram.config_writer import sync_extended_sources_config
from m12_extended_access.telegram.lock import TelegramSessionLock
from m12_extended_access.telegram.manager_validation import (
    build_state_snapshot,
    redact_raw_secret,
)
from m12_extended_access.telegram.models import (
    Retryable,
    TelegramCredentials,
    TelegramSettings,
    TelegramSourceError,
    TelegramTargetSpec,
    mask_phone,
    session_fingerprint,
)
from m12_extended_access.telegram.store import load_settings, save_settings

LOGIN_TTL_SECONDS: int = 300
MAX_CODE_ATTEMPTS: int = 3
MAX_TWOFA_ATTEMPTS: int = 3


class PendingLogin:
    def __init__(
        self,
        credentials: TelegramCredentials,
        phone_code_hash: str,
        temp_session: str,
        expires_at: float,
    ) -> None:
        self.credentials = credentials
        self.phone_code_hash = phone_code_hash
        self.temp_session = temp_session
        self.expires_at = expires_at
        self.stage = "code"
        self.code_attempts_remaining = MAX_CODE_ATTEMPTS
        self.twofa_attempts_remaining = MAX_TWOFA_ATTEMPTS


@asynccontextmanager
async def _open_auth_client(
    auth_factory: TelegramAuthClientFactory,
    lock: TelegramSessionLock,
    creds: TelegramCredentials,
    session_str: str | None,
) -> AsyncIterator[TelegramAuthClientProtocol]:
    try:
        with lock.acquire():
            client = auth_factory(creds.api_id, creds.api_hash.get_secret_value(), session_str)
            try:
                await client.connect()
                yield client
            finally:
                await client.disconnect()
    except Retryable as exc:
        raise TelegramApiError(409, str(exc)) from exc


async def request_login_code(
    auth_factory: TelegramAuthClientFactory,
    lock: TelegramSessionLock,
    creds: TelegramCredentials,
    monotonic: Callable[[], float],
) -> PendingLogin:
    async with _open_auth_client(auth_factory, lock, creds, None) as client:
        code_hash = await client.send_code_request(creds.phone)
        temp_session = client.export_session()
    return PendingLogin(
        credentials=creds,
        phone_code_hash=code_hash,
        temp_session=temp_session,
        expires_at=monotonic() + float(LOGIN_TTL_SECONDS),
    )


def commit_verified_login(
    context: RuntimeContext,
    stored: TelegramSettings,
    creds: TelegramCredentials,
    session_str: str,
) -> dict[str, object]:
    redact_raw_secret(context, session_str)
    logged_in_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    updated = stored.model_copy(
        update={
            "credentials": creds,
            "session": SecretStr(session_str),
            "logged_in_at": logged_in_at,
        }
    )
    save_settings(context.paths.repo_root, updated, context=context)
    fingerprint = session_fingerprint(session_str)
    context.logger.event(MODULE_ID, "INFO", "telegram_login_verified", {"fingerprint": fingerprint})
    return {
        "status": "logged_in",
        "masked_phone": mask_phone(creds.phone),
        "logged_in_at": logged_in_at,
        "session_fingerprint": fingerprint,
    }


async def run_code_sign_in(
    context: RuntimeContext,
    auth_factory: TelegramAuthClientFactory,
    lock: TelegramSessionLock,
    pending: PendingLogin,
    code: str,
) -> tuple[str, str, dict[str, object] | None]:
    creds = pending.credentials
    async with _open_auth_client(auth_factory, lock, creds, pending.temp_session) as client:
        outcome = await client.sign_in_code(creds.phone, code, pending.phone_code_hash)
        exported = client.export_session()
        committed: dict[str, object] | None = None
        if outcome == "ok":
            stored = _safe_load_for_commit(context)
            committed = commit_verified_login(context, stored, creds, exported)
    return (outcome, exported, committed)


async def run_password_sign_in(
    context: RuntimeContext,
    auth_factory: TelegramAuthClientFactory,
    lock: TelegramSessionLock,
    pending: PendingLogin,
    password: str,
) -> tuple[str, str, dict[str, object] | None]:
    creds = pending.credentials
    async with _open_auth_client(auth_factory, lock, creds, pending.temp_session) as client:
        outcome = await client.sign_in_password(password)
        exported = client.export_session()
        committed: dict[str, object] | None = None
        if outcome == "ok":
            stored = _safe_load_for_commit(context)
            committed = commit_verified_login(context, stored, creds, exported)
    return (outcome, exported, committed)


def _safe_load_for_commit(context: RuntimeContext) -> TelegramSettings:
    try:
        return load_settings(context.paths.repo_root, context=context)
    except TelegramSourceError:
        return TelegramSettings()


type SaveSettingsArgs = tuple[
    bool,
    tuple[TelegramTargetSpec, ...],
    tuple[SupportedIdentifier, ...],
    bool,
    bool,
]


def save_settings_under_lock(
    context: RuntimeContext,
    lock: TelegramSessionLock,
    save_args: SaveSettingsArgs,
) -> TelegramSettings:
    try:
        with lock.acquire():
            return _commit_saved_settings(context, save_args)
    except Retryable as exc:
        raise TelegramApiError(409, str(exc)) from exc


def _commit_saved_settings(
    context: RuntimeContext,
    save_args: SaveSettingsArgs,
) -> TelegramSettings:
    enabled, specs, identifiers, session_invalid, last_test_ok = save_args
    corrupt = False
    try:
        stored = load_settings(context.paths.repo_root, context=context)
    except TelegramSourceError:
        stored = TelegramSettings()
        corrupt = True
    valid = stored.session is not None and not corrupt and not session_invalid
    if enabled and (stored.credentials is None or not (last_test_ok or valid)):
        msg = "Complete login and test connection before enabling Telegram fallback"
        raise TelegramApiError(400, msg)
    updated = stored.model_copy(
        update={"enabled": enabled, "targets": specs, "supported_identifiers": identifiers}
    )
    save_settings(context.paths.repo_root, updated, context=context)
    sync_extended_sources_config(context.paths.repo_root, updated)
    return updated


def raise_attempt_error(
    field_name: str,
    attempts_left: int,
    *,
    invalid_msg: str,
    exhausted_msg: str,
) -> None:
    left = max(0, attempts_left)
    discarded = left == 0
    msg = exhausted_msg if discarded else invalid_msg
    raise TelegramApiError(
        422,
        msg,
        field_errors=((field_name, msg),),
        extra=(("attempts_remaining", left), ("discarded", discarded)),
    )


async def run_probe_with_lock(
    auth_factory: TelegramAuthClientFactory,
    lock: TelegramSessionLock,
    stored: TelegramSettings,
    primary: TelegramTargetSpec,
    timeout_seconds: float,
) -> TelegramProbeOutcome:
    if stored.credentials is None or stored.session is None:
        return TelegramProbeOutcome(ok=False, status="session invalid")
    session_str = stored.session.get_secret_value()
    async with _open_auth_client(auth_factory, lock, stored.credentials, session_str) as client:
        return await client.probe_target(primary.handle, primary.kind, timeout_seconds)


async def verify_saved_session(
    context: RuntimeContext,
    *,
    auth_client_factory: TelegramAuthClientFactory | None = None,
) -> tuple[bool, TelegramStateSnapshot, str]:
    try:
        stored = load_settings(context.paths.repo_root, context=context)
    except TelegramSourceError:
        snap = build_state_snapshot(
            TelegramSettings(), corrupt=True, session_invalid=True, last_test_ok=False
        )
        return (False, snap, "Session invalid")
    if stored.credentials is None or stored.session is None:
        snap = build_state_snapshot(
            stored, corrupt=False, session_invalid=False, last_test_ok=False
        )
        return (False, snap, "Not configured")
    factory = auth_client_factory or create_telethon_auth_client
    lock = TelegramSessionLock(context.paths.repo_root)
    session_str = stored.session.get_secret_value()
    async with _open_auth_client(factory, lock, stored.credentials, session_str) as client:
        authorized = await client.is_user_authorized()
    snap = build_state_snapshot(
        stored, corrupt=False, session_invalid=not authorized, last_test_ok=False
    )
    return (authorized, snap, "ok" if authorized else "Session invalid")
