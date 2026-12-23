import re
from collections.abc import Sequence

from pydantic import SecretStr, ValidationError

from m02_runtime.api import RuntimeContext
from m12_extended_access.contracts import (
    SupportedIdentifier,
    TelegramApiError,
    TelegramConnectionStatus,
    TelegramStateSnapshot,
    TelegramTargetView,
)
from m12_extended_access.telegram.models import (
    TelegramCredentials,
    TelegramSettings,
    TelegramTargetKind,
    TelegramTargetSpec,
    mask_phone,
    normalize_target_handle,
    session_fingerprint,
)

CODE_PATTERN: re.Pattern[str] = re.compile(r"^[0-9]{4,8}$")
VALID_IDENTIFIERS: frozenset[str] = frozenset({"doi", "isbn", "title"})


def redact_raw_secret(
    context: RuntimeContext, value: str | None, *, is_phone: bool = False
) -> None:
    if not value:
        return
    context.logger.redact_value(value)
    if is_phone:
        bare = value.lstrip("+")
        if bare:
            context.logger.redact_value(bare)


def _parse_api_id(raw: object) -> tuple[int | None, str | None]:
    err = "api_id must be a 5 to 10 digit integer"
    parsed: int | None = None
    if isinstance(raw, int) and not isinstance(raw, bool):
        parsed = raw
    elif isinstance(raw, str):
        cleaned = raw.strip()
        if cleaned.isdigit():
            parsed = int(cleaned)
    return (parsed, None) if parsed is not None else (None, err)


def validate_login_credentials(
    raw_api_id: object,
    raw_api_hash: str | None,
    raw_phone: str,
    stored: TelegramSettings,
) -> TelegramCredentials:
    errors: list[tuple[str, str]] = []
    parsed_id, id_err = _parse_api_id(raw_api_id)
    if id_err is not None:
        errors.append(("api_id", id_err))
    effective_hash = (raw_api_hash or "").strip()
    if not effective_hash and stored.credentials is not None:
        effective_hash = stored.credentials.api_hash.get_secret_value()
    if not effective_hash:
        errors.append(("api_hash", "api_hash must be 32 hexadecimal characters"))
    if errors or parsed_id is None:
        raise TelegramApiError(422, "Invalid Telegram credentials", field_errors=tuple(errors))
    try:
        return TelegramCredentials(
            api_id=parsed_id,
            api_hash=SecretStr(effective_hash),
            phone=raw_phone,
        )
    except ValidationError as exc:
        field_errs: list[tuple[str, str]] = []
        for item in exc.errors():
            field = ".".join(str(part) for part in item["loc"]) or "credentials"
            field_errs.append((field, str(item["msg"])))
        raise TelegramApiError(
            422, "Invalid Telegram credentials", field_errors=tuple(field_errs)
        ) from exc


def validate_code_input(raw_code: str | None) -> str:
    cleaned = (raw_code or "").strip()
    if CODE_PATTERN.fullmatch(cleaned) is None:
        raise TelegramApiError(
            422,
            "Invalid login code format",
            field_errors=(("code", "Enter the numeric login code sent by Telegram"),),
        )
    return cleaned


def validate_password_input(raw_password: str | None) -> str:
    cleaned = raw_password or ""
    if not cleaned.strip():
        raise TelegramApiError(
            422,
            "2FA password is required",
            field_errors=(("password", "Enter your Telegram two-step verification password"),),
        )
    return cleaned


def validate_targets_payload(
    raw_targets: Sequence[dict[str, object]],
    *,
    require_one_enabled: bool,
) -> tuple[TelegramTargetSpec, ...]:
    specs: list[TelegramTargetSpec] = []
    seen: set[str] = set()
    errors: list[tuple[str, str]] = []
    for index, item in enumerate(raw_targets):
        raw_handle = str(item.get("handle", "")).strip()
        raw_kind = str(item.get("kind", "bot")).strip().lower()
        kind: TelegramTargetKind = "group" if raw_kind == "group" else "bot"
        enabled = bool(item.get("enabled", True))
        if not raw_handle:
            continue
        field_name = "primary_handle" if index == 0 else f"targets.{index}.handle"
        try:
            normalized = normalize_target_handle(raw_handle, kind=kind)
            spec = TelegramTargetSpec(handle=normalized, kind=kind, enabled=enabled)
        except (ValueError, ValidationError) as exc:
            errors.append((field_name, str(exc)))
            continue
        if spec.handle not in seen:
            seen.add(spec.handle)
            specs.append(spec)
    if errors:
        raise TelegramApiError(422, "Invalid Telegram target handles", field_errors=tuple(errors))
    if require_one_enabled and not any(spec.enabled for spec in specs):
        raise TelegramApiError(
            422,
            "At least one Telegram bot or group handle is required",
            field_errors=(("primary_handle", "Enter a valid Telegram bot or group handle"),),
        )
    return tuple(specs)


def validate_identifiers_payload(
    raw_identifiers: Sequence[str],
) -> tuple[SupportedIdentifier, ...]:
    ordered: list[SupportedIdentifier] = []
    for item in raw_identifiers:
        cleaned = item.strip().lower()
        if cleaned == "doi" and "doi" not in ordered:
            ordered.append("doi")
        elif cleaned == "isbn" and "isbn" not in ordered:
            ordered.append("isbn")
        elif cleaned == "title" and "title" not in ordered:
            ordered.append("title")
        elif cleaned not in VALID_IDENTIFIERS:
            raise TelegramApiError(
                422,
                "Unsupported identifier kind",
                field_errors=(("supported_identifiers", f"Unsupported identifier: {cleaned}"),),
            )
    if not ordered:
        raise TelegramApiError(
            422,
            "Select at least one identifier",
            field_errors=(("supported_identifiers", "Select at least one identifier"),),
        )
    return tuple(ordered)


def targets_to_views(targets: tuple[TelegramTargetSpec, ...]) -> tuple[TelegramTargetView, ...]:
    return tuple(
        TelegramTargetView(handle=item.handle, kind=item.kind, enabled=item.enabled)
        for item in targets
    )


def build_state_snapshot(
    settings: TelegramSettings,
    *,
    corrupt: bool,
    session_invalid: bool,
    last_test_ok: bool,
) -> TelegramStateSnapshot:
    has_session = settings.session is not None and not corrupt
    invalid = corrupt or session_invalid
    status: TelegramConnectionStatus = (
        "session_invalid" if invalid else ("logged_in" if has_session else "not_configured")
    )
    masked = mask_phone(settings.credentials.phone) if settings.credentials is not None else None
    fingerprint = (
        session_fingerprint(settings.session)
        if settings.session is not None and not corrupt
        else None
    )
    return TelegramStateSnapshot(
        status=status,
        masked_phone=masked,
        logged_in_at=settings.logged_in_at if has_session else None,
        session_fingerprint=fingerprint,
        api_id=settings.credentials.api_id if settings.credentials is not None else None,
        has_api_hash=settings.credentials is not None,
        targets=targets_to_views(settings.targets),
        supported_identifiers=settings.supported_identifiers,
        enabled=settings.enabled,
        has_valid_session=has_session and not invalid,
        last_test_ok=last_test_ok and has_session and not invalid,
    )
