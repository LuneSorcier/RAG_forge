import math
from collections.abc import Callable, Sequence

from m02_runtime.api import RuntimeContext
from m12_extended_access.contracts import (
    MODULE_ID,
    TelegramApiError,
    TelegramAuthClientFactory,
    TelegramSettingsManagerProtocol,
    TelegramStateSnapshot,
    TelegramTestResult,
)
from m12_extended_access.telegram.auth_client import create_telethon_auth_client
from m12_extended_access.telegram.lock import TelegramSessionLock
from m12_extended_access.telegram.login_flow import (
    LOGIN_TTL_SECONDS,
    MAX_CODE_ATTEMPTS,
    MAX_TWOFA_ATTEMPTS,
    PendingLogin,
    raise_attempt_error,
    request_login_code,
    run_code_sign_in,
    run_password_sign_in,
    run_probe_with_lock,
    save_settings_under_lock,
)
from m12_extended_access.telegram.manager_validation import (
    build_state_snapshot,
    redact_raw_secret,
    validate_code_input,
    validate_identifiers_payload,
    validate_login_credentials,
    validate_password_input,
    validate_targets_payload,
)
from m12_extended_access.telegram.models import (
    Retryable,
    TelegramSettings,
    TelegramSourceError,
    TelegramTargetSpec,
    mask_phone,
)
from m12_extended_access.telegram.store import load_settings, sign_out

TEST_COOLDOWN_SECONDS: float = 15.0
TEST_TIMEOUT_SECONDS: float = 20.0


class TelegramSettingsManager(TelegramSettingsManagerProtocol):
    def __init__(
        self,
        context: RuntimeContext,
        *,
        auth_client_factory: TelegramAuthClientFactory | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        self._context = context
        self._auth_factory: TelegramAuthClientFactory = (
            auth_client_factory or create_telethon_auth_client
        )
        self._monotonic: Callable[[], float] = monotonic or context.clock.monotonic
        self._lock = TelegramSessionLock(context.paths.repo_root)
        self._pending: PendingLogin | None = None
        self._last_test_at: float | None = None
        self._last_test_ok: bool = False
        self._session_invalid: bool = False

    def _safe_load(self) -> tuple[TelegramSettings, bool]:
        try:
            return (load_settings(self._context.paths.repo_root, context=self._context), False)
        except TelegramSourceError:
            return (TelegramSettings(), True)

    def _clear_expired_pending(self) -> None:
        if self._pending is not None and self._monotonic() >= self._pending.expires_at:
            self._pending = None

    def _snapshot(
        self, settings: TelegramSettings, *, corrupt: bool = False
    ) -> TelegramStateSnapshot:
        return build_state_snapshot(
            settings,
            corrupt=corrupt,
            session_invalid=self._session_invalid,
            last_test_ok=self._last_test_ok,
        )

    def get_state(self) -> TelegramStateSnapshot:
        self._clear_expired_pending()
        settings, corrupt = self._safe_load()
        return self._snapshot(settings, corrupt=corrupt)

    async def send_code(
        self, api_id: object, api_hash: str | None, phone: str
    ) -> dict[str, object]:
        redact_raw_secret(self._context, api_hash)
        redact_raw_secret(self._context, phone, is_phone=True)
        self._clear_expired_pending()
        if self._pending is not None:
            msg = "A Telegram login is already in progress"
            raise TelegramApiError(409, msg)
        stored, _ = self._safe_load()
        creds = validate_login_credentials(api_id, api_hash, phone, stored)
        redact_raw_secret(self._context, creds.api_hash.get_secret_value())
        redact_raw_secret(self._context, creds.phone, is_phone=True)
        self._pending = await request_login_code(
            self._auth_factory, self._lock, creds, self._monotonic
        )
        self._context.logger.event(MODULE_ID, "INFO", "telegram_login_code_sent", {})
        return {
            "status": "code_sent",
            "expires_in_seconds": LOGIN_TTL_SECONDS,
            "attempts_remaining": MAX_CODE_ATTEMPTS,
            "masked_phone": mask_phone(creds.phone),
        }

    def _mark_logged_in(self) -> None:
        self._pending = None
        self._session_invalid = False
        self._last_test_ok = False

    async def _verify_code_stage(self, pending: PendingLogin, code: str) -> dict[str, object]:
        outcome, exported, committed = await run_code_sign_in(
            self._context, self._auth_factory, self._lock, pending, code
        )
        if outcome == "ok" and committed is not None:
            self._mark_logged_in()
            return committed
        if outcome == "2fa_required":
            pending.temp_session = exported
            pending.stage = "2fa"
            pending.twofa_attempts_remaining = MAX_TWOFA_ATTEMPTS
            return {"status": "2fa_required", "attempts_remaining": MAX_TWOFA_ATTEMPTS}
        if outcome == "expired_code":
            self._pending = None
            raise TelegramApiError(
                422,
                "Login code expired",
                field_errors=(("code", "Login code expired; send a new login code"),),
                extra=(("attempts_remaining", 0), ("discarded", True)),
            )
        pending.code_attempts_remaining -= 1
        if pending.code_attempts_remaining <= 0:
            self._pending = None
        raise_attempt_error(
            "code",
            pending.code_attempts_remaining,
            invalid_msg="Invalid login code",
            exhausted_msg="Too many invalid code attempts; send a new code",
        )
        return {}

    async def _verify_2fa_stage(self, pending: PendingLogin, password: str) -> dict[str, object]:
        outcome, _exported, committed = await run_password_sign_in(
            self._context, self._auth_factory, self._lock, pending, password
        )
        if outcome == "ok" and committed is not None:
            self._mark_logged_in()
            return committed
        pending.twofa_attempts_remaining -= 1
        if pending.twofa_attempts_remaining <= 0:
            self._pending = None
        raise_attempt_error(
            "password",
            pending.twofa_attempts_remaining,
            invalid_msg="Invalid 2FA password",
            exhausted_msg="Too many invalid 2FA attempts; start login again",
        )
        return {}

    async def verify(self, code: str | None, password: str | None) -> dict[str, object]:
        redact_raw_secret(self._context, code)
        redact_raw_secret(self._context, password)
        self._clear_expired_pending()
        if self._pending is None:
            msg = "No active login request or login code expired"
            raise TelegramApiError(400, msg)
        if self._pending.stage == "2fa":
            return await self._verify_2fa_stage(self._pending, validate_password_input(password))
        return await self._verify_code_stage(self._pending, validate_code_input(code))

    async def sign_out(self) -> TelegramStateSnapshot:
        try:
            with self._lock.acquire():
                updated = sign_out(self._context.paths.repo_root, context=self._context)
                self._pending = None
                self._last_test_ok = False
                self._session_invalid = False
        except Retryable as exc:
            raise TelegramApiError(409, str(exc)) from exc
        self._context.logger.event(MODULE_ID, "INFO", "telegram_signed_out", {})
        return self._snapshot(updated)

    def _primary_target_for_test(
        self,
        raw_targets: Sequence[dict[str, object]] | None,
        stored: TelegramSettings,
    ) -> TelegramTargetSpec:
        if raw_targets is not None:
            specs = validate_targets_payload(raw_targets, require_one_enabled=True)
            return next(spec for spec in specs if spec.enabled)
        enabled_stored = [spec for spec in stored.targets if spec.enabled]
        if not enabled_stored:
            raise TelegramApiError(
                422,
                "Primary handle is required before testing",
                field_errors=(("primary_handle", "Enter a valid Telegram bot or group handle"),),
            )
        return enabled_stored[0]

    def _check_test_cooldown(self) -> None:
        if self._last_test_at is None:
            return
        elapsed = self._monotonic() - self._last_test_at
        if elapsed < TEST_COOLDOWN_SECONDS:
            retry_after = max(1, math.ceil(TEST_COOLDOWN_SECONDS - elapsed))
            raise TelegramApiError(
                429,
                f"Test connection is rate-limited; retry in {retry_after}s",
                extra=(("retry_after_seconds", retry_after),),
            )

    async def test_connection(
        self, targets: Sequence[dict[str, object]] | None
    ) -> TelegramTestResult:
        stored, corrupt = self._safe_load()
        primary = self._primary_target_for_test(targets, stored)
        self._check_test_cooldown()
        if corrupt or stored.credentials is None or stored.session is None:
            self._last_test_ok = False
            self._session_invalid = corrupt
            return TelegramTestResult(ok=False, status="session invalid", latency_ms=0)
        start = self._monotonic()
        outcome = await run_probe_with_lock(
            self._auth_factory, self._lock, stored, primary, TEST_TIMEOUT_SECONDS
        )
        self._last_test_at = self._monotonic()
        latency_ms = max(0, int((self._last_test_at - start) * 1000.0))
        self._last_test_ok = outcome.ok
        self._session_invalid = outcome.status == "session invalid"
        self._context.logger.event(
            MODULE_ID,
            "INFO" if outcome.ok else "WARNING",
            "telegram_test_completed",
            {"ok": outcome.ok, "status": outcome.status, "latency_ms": latency_ms},
        )
        return TelegramTestResult(
            ok=outcome.ok,
            status=outcome.status,
            latency_ms=latency_ms,
            display_name=outcome.display_name,
        )

    async def save(
        self,
        *,
        enabled: bool,
        targets: Sequence[dict[str, object]],
        supported_identifiers: Sequence[str],
    ) -> dict[str, object]:
        specs = validate_targets_payload(targets, require_one_enabled=enabled)
        identifiers = validate_identifiers_payload(supported_identifiers)
        synced_specs = tuple(
            spec.model_copy(update={"supported_identifiers": identifiers}) for spec in specs
        )
        updated = save_settings_under_lock(
            self._context,
            self._lock,
            (enabled, synced_specs, identifiers, self._session_invalid, self._last_test_ok),
        )
        self._context.logger.event(
            MODULE_ID,
            "INFO",
            "telegram_settings_saved",
            {"enabled": enabled, "targets": len(specs)},
        )
        snapshot = self._snapshot(updated)
        return {"saved": True, **snapshot.model_dump(mode="json")}


def create_telegram_manager(
    context: RuntimeContext,
    *,
    auth_client_factory: TelegramAuthClientFactory | None = None,
    monotonic: Callable[[], float] | None = None,
) -> TelegramSettingsManagerProtocol:
    return TelegramSettingsManager(
        context, auth_client_factory=auth_client_factory, monotonic=monotonic
    )
