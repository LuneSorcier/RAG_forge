import json
import secrets
from pathlib import Path

from pydantic import ValidationError

from m02_runtime.api import RuntimeContext
from m12_extended_access.telegram.dpapi import (
    protect_secret,
    restrict_path_to_current_user,
    unprotect_secret,
)
from m12_extended_access.telegram.models import (
    TelegramCredentials,
    TelegramSettings,
    TelegramSourceError,
)

VAR_FOLDER: str = "var"
SETTINGS_SUBFOLDER: str = "settings"
SETTINGS_FILENAME: str = "telegram.json"


def settings_file_path(repo_root: Path) -> Path:
    return repo_root.resolve() / VAR_FOLDER / SETTINGS_SUBFOLDER / SETTINGS_FILENAME


def _redact_text(context: RuntimeContext | None, value: object, *, is_phone: bool = False) -> None:
    if context is None or not isinstance(value, str) or not value:
        return
    context.logger.redact_value(value)
    if is_phone:
        bare = value.lstrip("+")
        if bare:
            context.logger.redact_value(bare)


def redact_telegram_settings(
    settings: TelegramSettings,
    context: RuntimeContext | None,
) -> None:
    if settings.credentials is not None:
        _redact_text(context, settings.credentials.api_hash.get_secret_value())
        _redact_text(context, settings.credentials.phone, is_phone=True)
    if settings.session is not None:
        _redact_text(context, settings.session.get_secret_value())


def _write_private_text_atomically(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    restrict_path_to_current_user(target.parent)
    temporary = target.with_name(f"{target.name}.{secrets.token_hex(4)}.tmp")
    try:
        temporary.write_bytes(text.encode("utf-8"))
        restrict_path_to_current_user(temporary)
        temporary.replace(target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _serialize_credentials(credentials: TelegramCredentials | None) -> dict[str, object] | None:
    if credentials is None:
        return None
    return {
        "api_id": credentials.api_id,
        "api_hash": protect_secret(credentials.api_hash.get_secret_value()),
        "phone": credentials.phone,
    }


def _serialize_settings(settings: TelegramSettings) -> dict[str, object]:
    session_encoded = (
        protect_secret(settings.session.get_secret_value())
        if settings.session is not None
        else None
    )
    return {
        "enabled": settings.enabled,
        "credentials": _serialize_credentials(settings.credentials),
        "session": session_encoded,
        "logged_in_at": settings.logged_in_at,
        "targets": [target.model_dump(mode="json") for target in settings.targets],
        "supported_identifiers": list(settings.supported_identifiers),
        "best_effort": settings.best_effort,
    }


def _decrypt_optional_secret(raw: object, field_name: str) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        msg = f"Stored Telegram {field_name} must be a DPAPI string"
        raise TelegramSourceError(msg)
    return unprotect_secret(raw)


def _decrypt_credentials_payload(raw_creds: object) -> dict[str, object] | None:
    if raw_creds is None:
        return None
    if not isinstance(raw_creds, dict):
        msg = "Stored Telegram credentials must be a JSON object"
        raise TelegramSourceError(msg)
    decrypted = dict(raw_creds)
    decrypted["api_hash"] = _decrypt_optional_secret(raw_creds.get("api_hash"), "api_hash")
    return decrypted


def save_settings(
    repo_root: Path,
    settings: TelegramSettings,
    *,
    context: RuntimeContext | None = None,
) -> Path:
    redact_telegram_settings(settings, context)
    payload = _serialize_settings(settings)
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    target = settings_file_path(repo_root)
    _write_private_text_atomically(target, serialized)
    return target


def _redact_raw_decrypted(hydrated: dict[str, object], context: RuntimeContext | None) -> None:
    _redact_text(context, hydrated.get("session"))
    raw_creds = hydrated.get("credentials")
    if isinstance(raw_creds, dict):
        _redact_text(context, raw_creds.get("api_hash"))
        _redact_text(context, raw_creds.get("phone"), is_phone=True)


def _safe_validation_error(exc: ValidationError) -> str:
    first = exc.errors()[0]
    field = ".".join(str(part) for part in first["loc"]) or "settings"
    return f"Telegram settings failed validation at {field}: {first['msg']}"


def load_settings(
    repo_root: Path,
    *,
    context: RuntimeContext | None = None,
) -> TelegramSettings:
    target = settings_file_path(repo_root)
    if not target.is_file():
        return TelegramSettings()
    try:
        raw_text = target.read_text(encoding="utf-8")
        raw_obj: object = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        msg = "Telegram settings file is unreadable or corrupt JSON"
        raise TelegramSourceError(msg) from exc
    if not isinstance(raw_obj, dict):
        msg = "Telegram settings file must contain a JSON object"
        raise TelegramSourceError(msg)
    hydrated = dict(raw_obj)
    hydrated["credentials"] = _decrypt_credentials_payload(raw_obj.get("credentials"))
    hydrated["session"] = _decrypt_optional_secret(raw_obj.get("session"), "session")
    _redact_raw_decrypted(hydrated, context)
    try:
        settings = TelegramSettings.model_validate(hydrated)
    except ValidationError as exc:
        raise TelegramSourceError(_safe_validation_error(exc)) from exc
    redact_telegram_settings(settings, context)
    return settings


def sign_out(
    repo_root: Path,
    *,
    context: RuntimeContext | None = None,
) -> TelegramSettings:
    try:
        current = load_settings(repo_root, context=context)
    except TelegramSourceError:
        settings_file_path(repo_root).unlink(missing_ok=True)
        return TelegramSettings()
    updated = current.model_copy(update={"session": None, "logged_in_at": None})
    save_settings(repo_root, updated, context=context)
    return updated
