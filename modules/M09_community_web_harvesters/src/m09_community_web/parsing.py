import html
import re
from collections.abc import Sequence
from datetime import UTC, datetime

from m02_runtime.contracts import JsonValue
from m06_harvest_core.contracts import DiscoveredCandidate, ProviderResponseInvalid

MODULE_ID: str = "M09"
TAG_PATTERN: re.Pattern[str] = re.compile(r"<[^>]+>")
WHITESPACE_PATTERN: re.Pattern[str] = re.compile(r"\s+")
YEAR_PATTERN: re.Pattern[str] = re.compile(r"\b(1[5-9]\d{2}|20\d{2}|2100)\b")
MIN_VALID_YEAR: int = 1500
MAX_VALID_YEAR: int = 2100
ALLOWED_HTTP_PREFIXES: tuple[str, ...] = ("http://", "https://")


def clean_plain_text(raw_text: str | None) -> str:
    if not raw_text:
        return ""
    stripped = TAG_PATTERN.sub(" ", raw_text)
    unescaped = html.unescape(stripped)
    return WHITESPACE_PATTERN.sub(" ", unescaped).strip()


def string_value(value: JsonValue) -> str | None:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    return None


def http_url_value(value: JsonValue) -> str | None:
    text = string_value(value)
    if text is None or not text.startswith(ALLOWED_HTTP_PREFIXES):
        return None
    return text


def mapping_value(value: JsonValue) -> dict[str, JsonValue] | None:
    return value if isinstance(value, dict) else None


def list_value(value: JsonValue) -> list[JsonValue]:
    return value if isinstance(value, list) else []


def int_value(value: JsonValue) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    return None


def number_value(value: JsonValue) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def extract_year(raw_value: JsonValue) -> int | None:
    if isinstance(raw_value, bool):
        return None
    if isinstance(raw_value, int):
        return raw_value if MIN_VALID_YEAR <= raw_value <= MAX_VALID_YEAR else None
    if isinstance(raw_value, str):
        match = YEAR_PATTERN.search(raw_value)
        if match is not None:
            return int(match.group(1))
    return None


def year_from_epoch(raw_value: JsonValue) -> int | None:
    seconds = number_value(raw_value)
    if seconds is None:
        return None
    try:
        year = datetime.fromtimestamp(seconds, tz=UTC).year
    except (OSError, OverflowError, ValueError):
        return None
    return year if MIN_VALID_YEAR <= year <= MAX_VALID_YEAR else None


def require_json_object(payload: JsonValue, source_name: str) -> dict[str, JsonValue]:
    if not isinstance(payload, dict):
        message = f"{source_name} returned a non-object JSON payload"
        raise ProviderResponseInvalid(message)
    return payload


def require_json_list(value: JsonValue, source_name: str, field_name: str) -> list[JsonValue]:
    if not isinstance(value, list):
        message = f"{source_name} payload field '{field_name}' is not a list"
        raise ProviderResponseInvalid(message)
    return value


def collect_round_robin(
    buckets: Sequence[Sequence[DiscoveredCandidate]], limit: int
) -> tuple[DiscoveredCandidate, ...]:
    if limit <= 0 or not buckets:
        return ()
    selected: list[DiscoveredCandidate] = []
    seen_urls: set[str] = set()
    max_depth = max((len(bucket) for bucket in buckets), default=0)
    for position in range(max_depth):
        for bucket in buckets:
            if position >= len(bucket):
                continue
            candidate = bucket[position]
            if candidate.landing_url in seen_urls:
                continue
            seen_urls.add(candidate.landing_url)
            selected.append(candidate)
            if len(selected) >= limit:
                return tuple(selected)
    return tuple(selected)
