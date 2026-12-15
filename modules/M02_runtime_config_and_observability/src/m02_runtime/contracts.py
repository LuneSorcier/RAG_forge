import builtins
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Literal, NewType, Protocol, Self

from pydantic import BaseModel, BeforeValidator, Field, SecretStr

type SourceKind = Literal["academic_paper", "book", "web_community", "web_page"]
type LanguageCode = Literal[
    "en",
    "zh",
    "ru",
    "de",
    "fr",
    "es",
    "pt",
    "hi",
    "bn",
    "ar",
    "ja",
    "ko",
    "pl",
    "tr",
    "el",
    "it",
    "nl",
    "la",
    "ur",
    "ta",
    "mr",
    "id",
    "vi",
    "th",
    "tl",
    "sw",
    "yo",
    "am",
    "ha",
    "uk",
    "ro",
    "hu",
    "uz",
]
type ScriptName = Literal[
    "latin",
    "cyrillic",
    "greek",
    "arabic",
    "devanagari",
    "bengali",
    "tamil",
    "thai",
    "ethiopic",
    "han",
    "kana",
    "hangul",
]
type JsonValue = str | int | float | bool | list[JsonValue] | dict[str, JsonValue] | None
type ExecutionMode = Literal["full_auto", "review_plan"]
type DepthProfileName = Literal["quick", "standard", "deep", "mariana_deep"]
type ProcessKind = Literal["cli", "web", "mcp", "selftest"]
type LogLevel = Literal["INFO", "WARNING", "ERROR"]
type LogValue = str | int | float | bool | None
type LogPayload = Mapping[str, LogValue]

CanonicalSourceId = NewType("CanonicalSourceId", str)
RunId = NewType("RunId", str)

SUPPORTED_LANGUAGES: tuple[LanguageCode, ...] = (
    "en",
    "zh",
    "ru",
    "de",
    "fr",
    "es",
    "pt",
    "hi",
    "bn",
    "ar",
    "ja",
    "ko",
    "pl",
    "tr",
    "el",
    "it",
    "nl",
    "la",
    "ur",
    "ta",
    "mr",
    "id",
    "vi",
    "th",
    "tl",
    "sw",
    "yo",
    "am",
    "ha",
    "uk",
    "ro",
    "hu",
    "uz",
)
LANGUAGE_SCRIPT: MappingProxyType[LanguageCode, ScriptName] = MappingProxyType(
    {
        "en": "latin",
        "zh": "han",
        "ru": "cyrillic",
        "de": "latin",
        "fr": "latin",
        "es": "latin",
        "pt": "latin",
        "hi": "devanagari",
        "bn": "bengali",
        "ar": "arabic",
        "ja": "kana",
        "ko": "hangul",
        "pl": "latin",
        "tr": "latin",
        "el": "greek",
        "it": "latin",
        "nl": "latin",
        "la": "latin",
        "ur": "arabic",
        "ta": "tamil",
        "mr": "devanagari",
        "id": "latin",
        "vi": "latin",
        "th": "thai",
        "tl": "latin",
        "sw": "latin",
        "yo": "latin",
        "am": "ethiopic",
        "ha": "latin",
        "uk": "cyrillic",
        "ro": "latin",
        "hu": "latin",
        "uz": "latin",
    }
)
UNSPACED_SCRIPTS: frozenset[ScriptName] = frozenset({"han", "kana", "hangul", "thai"})
DEPTH_BUDGETS: MappingProxyType[DepthProfileName, tuple[int, int]] = MappingProxyType(
    {
        "quick": (15, 7),
        "standard": (40, 20),
        "deep": (100, 50),
        "mariana_deep": (250, 125),
    }
)
RUNTIME_SCHEMA_VERSION: str = "2.0"


class RuntimeOpenRequest(BaseModel, frozen=True, extra="forbid"):
    repo_root: Path = Field(description="App folder that holds config/, modules/ and run.bat")
    process_kind: ProcessKind = Field(description="Program opening the runtime; part of run_id")
    cache_root: Path | None = Field(
        default=None,
        description="Folder holding models/ and ms-playwright/ instead of repo_root/.runtime",
    )


class ConfigInvalid(builtins.ValueError):
    def __init__(self, section: str, field: str, message: str) -> None:
        super().__init__(message)
        self.section = section
        self.field = field
        self.message = message

    @classmethod
    def for_problem(cls, section: str, field: str, problem: str) -> Self:
        return cls(section, field, f"{section}.{field} {problem}")


class Cancelled(builtins.Exception):
    def __init__(self, message: str = "The run was cancelled") -> None:
        super().__init__(message)


class Clock(Protocol):
    def now_utc(self) -> datetime: ...

    def monotonic(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


@dataclass(frozen=True)
class PortablePaths:
    repo_root: Path
    config_dir: Path
    runtime_config_file: Path
    secrets_file: Path
    extended_sources_config_file: Path
    extended_sources_mirrors_file: Path
    selectors_manifest_file: Path
    selectors_local_file: Path
    runtime_dir: Path
    locks_dir: Path
    models_dir: Path
    browsers_dir: Path
    staging_dir: Path
    knowledge_bases_dir: Path
    app_runtime_logs_dir: Path


MAX_CONTACT_EMAIL_LENGTH: int = 254
MIN_PRINTABLE_ASCII: int = 32
DEL_ASCII: int = 127
INVALID_CONTACT_EMAIL_MESSAGE: str = (
    "contact_email must be a valid email address (for example, name@example.org)"
)
CONTACT_EMAIL_PATTERN: re.Pattern[str] = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)


def normalize_contact_email(raw: str | None) -> str:
    if raw is None:
        return ""
    cleaned = raw.strip()
    if not cleaned:
        return ""
    if any(ord(ch) < MIN_PRINTABLE_ASCII or ord(ch) == DEL_ASCII for ch in raw):
        raise ValueError(INVALID_CONTACT_EMAIL_MESSAGE)
    if len(cleaned) > MAX_CONTACT_EMAIL_LENGTH or CONTACT_EMAIL_PATTERN.fullmatch(cleaned) is None:
        raise ValueError(INVALID_CONTACT_EMAIL_MESSAGE)
    return cleaned


def _validate_optional_contact_email(value: object) -> SecretStr | None:
    if value is None:
        return None
    if isinstance(value, SecretStr):
        cleaned = normalize_contact_email(value.get_secret_value())
        return SecretStr(cleaned) if cleaned else None
    if isinstance(value, str):
        cleaned = normalize_contact_email(value)
        return SecretStr(cleaned) if cleaned else None
    raise ValueError(INVALID_CONTACT_EMAIL_MESSAGE)


type EphemeralContactEmail = Annotated[
    SecretStr | None, BeforeValidator(_validate_optional_contact_email)
]
