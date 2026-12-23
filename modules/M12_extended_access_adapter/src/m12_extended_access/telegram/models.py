import hashlib
import re
from typing import Literal, Self
from urllib.parse import SplitResult, parse_qs, urlsplit

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator

from m12_extended_access import contracts as m12_contracts
from m12_extended_access.contracts import SupportedIdentifier, TelegramSourceError

__all__ = (
    "DEFAULT_TELEGRAM_IDENTIFIERS",
    "Challenge",
    "Miss",
    "Retryable",
    "TelegramCredentials",
    "TelegramSettings",
    "TelegramSourceError",
    "TelegramTargetKind",
    "TelegramTargetSpec",
    "Unconfigured",
    "mask_phone",
    "normalize_target_handle",
    "session_fingerprint",
)

type TelegramTargetKind = Literal["bot", "group"]

ALLOWED_URL_SCHEMES: frozenset[str] = frozenset({"tg", "http", "https"})
TELEGRAM_WEB_HOSTS: frozenset[str] = frozenset({"t.me", "telegram.me", "telegram.dog"})
DEFAULT_TELEGRAM_IDENTIFIERS: tuple[SupportedIdentifier, ...] = ("doi", "isbn", "title")
API_ID_MIN: int = 10_000
API_ID_MAX: int = 9_999_999_999
API_HASH_PATTERN: re.Pattern[str] = re.compile(r"^[0-9a-fA-F]{32}$")
PHONE_E164_PATTERN: re.Pattern[str] = re.compile(r"^\+[1-9][0-9]{6,14}$")
HANDLE_PATTERN: re.Pattern[str] = re.compile(r"^[a-z][a-z0-9_]{3,31}$")
GROUP_ID_PATTERN: re.Pattern[str] = re.compile(r"^-[0-9]{5,20}$")
MIN_PRINTABLE_ASCII: int = 32
DEL_ASCII: int = 127
FINGERPRINT_HEX_LEN: int = 12
MASK_MIN_STARS: int = 4
PHONE_PREFIX_DIGITS: int = 2
PHONE_SUFFIX_DIGITS: int = 2
SHORT_PHONE_LEN: int = 9


class Unconfigured(m12_contracts.TelegramSourceError):
    pass


class Miss(m12_contracts.TelegramSourceError):
    pass


class Challenge(m12_contracts.TelegramSourceError):
    pass


class Retryable(m12_contracts.TelegramSourceError):
    pass


def _reject_control_or_whitespace(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        msg = f"{label} must not be blank"
        raise ValueError(msg)
    for char in cleaned:
        code = ord(char)
        if code < MIN_PRINTABLE_ASCII or code == DEL_ASCII or char.isspace():
            msg = f"{label} contains forbidden whitespace or control characters"
            raise ValueError(msg)
    return cleaned


def _validate_url_authority(parsed: SplitResult) -> None:
    if parsed.username is not None or parsed.password is not None or parsed.fragment:
        msg = "Telegram target URL must not include credentials or fragment"
        raise ValueError(msg)
    try:
        port = parsed.port
    except ValueError as exc:
        msg = "Telegram target URL has an invalid port"
        raise ValueError(msg) from exc
    if port is not None:
        msg = "Telegram target URL must not specify a port"
        raise ValueError(msg)


def _extract_tg_candidate(parsed: SplitResult) -> str:
    netloc = parsed.netloc
    path = parsed.path.rstrip("/")
    if netloc.lower() == "resolve":
        if path or not parsed.query:
            msg = "Malformed tg resolve link"
            raise ValueError(msg)
        params = parse_qs(parsed.query, strict_parsing=True)
        domains = params.get("domain")
        if set(params) != {"domain"} or not domains or len(domains) != 1:
            msg = "tg resolve link must provide a single domain parameter"
            raise ValueError(msg)
        return domains[0]
    if parsed.query or path:
        msg = "Malformed tg target link"
        raise ValueError(msg)
    return netloc


def _extract_web_candidate(parsed: SplitResult) -> str:
    host = (parsed.hostname or "").lower()
    if host not in TELEGRAM_WEB_HOSTS or parsed.query or not parsed.path.startswith("/"):
        msg = "Unsupported Telegram target host or query"
        raise ValueError(msg)
    segment = parsed.path.removeprefix("/").removesuffix("/")
    if not segment or "/" in segment:
        msg = "Telegram web link must contain a single handle path segment"
        raise ValueError(msg)
    return segment


def _extract_schemeless_candidate(cleaned: str) -> str:
    lowered = cleaned.lower()
    for host in TELEGRAM_WEB_HOSTS:
        prefix = f"{host}/"
        if lowered.startswith(prefix):
            tail = cleaned[len(prefix) :].removesuffix("/")
            if not tail or any(mark in tail for mark in ("/", "?", "#")):
                msg = "Malformed Telegram web handle"
                raise ValueError(msg)
            return tail
    stripped = cleaned.removesuffix("/")
    if any(mark in stripped for mark in ("/", "?", "#", ":")):
        msg = "Malformed Telegram handle"
        raise ValueError(msg)
    return stripped


def _extract_raw_candidate(cleaned: str) -> str:
    if "://" not in cleaned:
        return _extract_schemeless_candidate(cleaned)
    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in ALLOWED_URL_SCHEMES:
        msg = f"Unsupported Telegram target scheme: {scheme or 'empty'}"
        raise ValueError(msg)
    _validate_url_authority(parsed)
    if scheme == "tg":
        return _extract_tg_candidate(parsed)
    return _extract_web_candidate(parsed)


def normalize_target_handle(raw: str, *, kind: TelegramTargetKind = "bot") -> str:
    cleaned = _reject_control_or_whitespace(raw, "target handle")
    candidate = _extract_raw_candidate(cleaned)
    if candidate.startswith("@"):
        candidate = candidate[1:]
    if kind == "group" and GROUP_ID_PATTERN.fullmatch(candidate) is not None:
        return candidate
    normalized = candidate.lower()
    if HANDLE_PATTERN.fullmatch(normalized) is None:
        msg = f"Invalid Telegram {kind} handle"
        raise ValueError(msg)
    return normalized


def mask_phone(phone: str) -> str:
    cleaned = _reject_control_or_whitespace(phone, "phone")
    if PHONE_E164_PATTERN.fullmatch(cleaned) is None:
        msg = "phone must be in E.164 format (+ followed by 7 to 15 digits)"
        raise ValueError(msg)
    digits = cleaned[1:]
    prefix_len = 1 if len(digits) < SHORT_PHONE_LEN else PHONE_PREFIX_DIGITS
    hidden_count = max(MASK_MIN_STARS, len(digits) - prefix_len - PHONE_SUFFIX_DIGITS)
    return f"+{digits[:prefix_len]}{'*' * hidden_count}{digits[-PHONE_SUFFIX_DIGITS:]}"


def session_fingerprint(session: str | SecretStr) -> str:
    plain = session.get_secret_value() if isinstance(session, SecretStr) else session
    if not plain or not plain.strip():
        msg = "session must not be blank"
        raise ValueError(msg)
    digest = hashlib.sha256(plain.encode("utf-8")).hexdigest()[:FINGERPRINT_HEX_LEN]
    return f"sha256:{digest}"


def _dedupe_identifiers(
    values: tuple[SupportedIdentifier, ...],
) -> tuple[SupportedIdentifier, ...]:
    ordered = tuple(dict.fromkeys(values))
    if not ordered:
        msg = "supported_identifiers must not be empty"
        raise ValueError(msg)
    return ordered


class TelegramCredentials(BaseModel, frozen=True, extra="forbid"):
    api_id: int = Field(
        strict=True,
        ge=API_ID_MIN,
        le=API_ID_MAX,
        description="Telegram application numeric ID (5 to 10 digits)",
    )
    api_hash: SecretStr = Field(description="Telegram application 32-char hexadecimal hash")
    phone: str = Field(description="Account phone number in E.164 format")

    @field_validator("api_hash")
    @classmethod
    def _validate_api_hash(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if API_HASH_PATTERN.fullmatch(raw) is None:
            msg = "api_hash must be exactly 32 hexadecimal characters"
            raise ValueError(msg)
        return SecretStr(raw.lower())

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, value: str) -> str:
        cleaned = _reject_control_or_whitespace(value, "phone")
        if PHONE_E164_PATTERN.fullmatch(cleaned) is None:
            msg = "phone must be in E.164 format (+ followed by 7 to 15 digits)"
            raise ValueError(msg)
        return cleaned


class TelegramTargetSpec(BaseModel, frozen=True, extra="forbid"):
    handle: str = Field(description="Normalized Telegram bot username or group chat identifier")
    kind: TelegramTargetKind = Field(default="bot", description="bot for 1-on-1 or group chat")
    enabled: bool = Field(default=True, description="Whether this target is enabled")
    supported_identifiers: tuple[SupportedIdentifier, ...] = Field(
        default=DEFAULT_TELEGRAM_IDENTIFIERS,
        description="Identifier kinds supported by this target in preference order",
    )

    @field_validator("supported_identifiers")
    @classmethod
    def _check_identifiers(
        cls, value: tuple[SupportedIdentifier, ...]
    ) -> tuple[SupportedIdentifier, ...]:
        return _dedupe_identifiers(value)

    @model_validator(mode="after")
    def _normalize_handle(self) -> Self:
        normalized = normalize_target_handle(self.handle, kind=self.kind)
        if normalized != self.handle:
            object.__setattr__(self, "handle", normalized)
        return self


class TelegramSettings(BaseModel, frozen=True, extra="forbid"):
    enabled: bool = Field(default=False, description="Master switch for Telegram fallback")
    credentials: TelegramCredentials | None = Field(
        default=None, description="Telegram API credentials and E.164 phone"
    )
    session: SecretStr | None = Field(
        default=None, description="Telethon StringSession secret when signed in"
    )
    logged_in_at: str | None = Field(
        default=None, description="UTC ISO-8601 timestamp when session was established"
    )
    targets: tuple[TelegramTargetSpec, ...] = Field(
        default=(), description="Ordered Telegram bots or optional group chats"
    )
    supported_identifiers: tuple[SupportedIdentifier, ...] = Field(
        default=DEFAULT_TELEGRAM_IDENTIFIERS,
        description="Default identifier order written to extended_sources_config.yaml",
    )
    best_effort: bool = Field(default=True, description="Non-blocking best-effort fallback flag")

    @field_validator("supported_identifiers")
    @classmethod
    def _check_identifiers(
        cls, value: tuple[SupportedIdentifier, ...]
    ) -> tuple[SupportedIdentifier, ...]:
        return _dedupe_identifiers(value)
