import html
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from urllib.parse import unquote, urlsplit

from m02_runtime.contracts import JsonValue
from m06_harvest_core.contracts import DiscoveredCandidate, ProviderResponseInvalid

MODULE_ID: str = "M09"
TAG_PATTERN: re.Pattern[str] = re.compile(r"<[^>]+>")
WHITESPACE_PATTERN: re.Pattern[str] = re.compile(r"\s+")
YEAR_PATTERN: re.Pattern[str] = re.compile(r"\b(1[5-9]\d{2}|20\d{2}|2100)\b")
MIN_VALID_YEAR: int = 1500
MAX_VALID_YEAR: int = 2100
ALLOWED_HTTP_PREFIXES: tuple[str, ...] = ("http://", "https://")
BLOCKED_NON_DOCUMENT_HOSTS: frozenset[str] = frozenset(
    {
        "youtube.com",
        "youtu.be",
        "vimeo.com",
        "tiktok.com",
        "instagram.com",
        "facebook.com",
        "x.com",
        "twitter.com",
    }
)
HOST_PREFIXES: tuple[str, ...] = ("www.", "m.")
DOI_RESOLVER_HOSTS: frozenset[str] = frozenset({"doi.org", "dx.doi.org"})
ARXIV_HOSTS: frozenset[str] = frozenset({"arxiv.org", "export.arxiv.org"})
HTTP_SCHEMES: frozenset[str] = frozenset({"http", "https"})
DOI_CORE_PATTERN: re.Pattern[str] = re.compile(r"^10\.\d{4,9}/[^\s?#]+$")
URL_DOI_PATH_PATTERN: re.Pattern[str] = re.compile(
    r"/doi/(?:(?:abs|full|pdf|epdf|pdfdirect)/)?(10\.\d{4,9}/[^\s?#]+)",
    re.IGNORECASE,
)
ARXIV_VERSION_PATTERN: re.Pattern[str] = re.compile(r"v\d+$", re.IGNORECASE)
ARXIV_URL_PATH_PATTERN: re.Pattern[str] = re.compile(
    r"^/(?:abs|pdf)/((?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z-]+)?/\d{7})(?:v\d+)?)(?:\.pdf)?$",
    re.IGNORECASE,
)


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


def is_blocked_non_document_host(url: str) -> bool:
    try:
        hostname = (urlsplit(url.strip()).hostname or "").lower().rstrip(".")
    except ValueError:
        return True
    if not hostname:
        return True
    return any(
        hostname == blocked or hostname.endswith(f".{blocked}")
        for blocked in BLOCKED_NON_DOCUMENT_HOSTS
    )


def _normalized_host(raw_host: str | None) -> str:
    host = (raw_host or "").lower().rstrip(".")
    for prefix in HOST_PREFIXES:
        if host.startswith(prefix):
            return host.removeprefix(prefix)
    return host


def extract_doi_from_url(url: str) -> str | None:
    try:
        parts = urlsplit(url.strip())
        host = _normalized_host(parts.hostname)
    except ValueError:
        return None
    if parts.scheme.lower() not in HTTP_SCHEMES or not host:
        return None
    path = unquote(parts.path).rstrip("/")
    if host in DOI_RESOLVER_HOSTS:
        candidate = path.lstrip("/")
        return candidate.lower() if DOI_CORE_PATTERN.fullmatch(candidate) else None
    match = URL_DOI_PATH_PATTERN.search(path)
    return match.group(1).rstrip("/").lower() if match is not None else None


def extract_arxiv_from_url(url: str) -> str | None:
    try:
        parts = urlsplit(url.strip())
        host = _normalized_host(parts.hostname)
    except ValueError:
        return None
    if parts.scheme.lower() not in HTTP_SCHEMES or host not in ARXIV_HOSTS:
        return None
    path = unquote(parts.path).rstrip("/")
    match = ARXIV_URL_PATH_PATTERN.fullmatch(path)
    if match is None:
        return None
    return ARXIV_VERSION_PATTERN.sub("", match.group(1)) or None


def build_web_download_urls(url: str, arxiv_id: str | None) -> tuple[str, ...]:
    if arxiv_id is None:
        return (url,)
    pdf_url = f"https://arxiv.org/pdf/{arxiv_id}"
    return (pdf_url,) if url == pdf_url else (pdf_url, url)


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
