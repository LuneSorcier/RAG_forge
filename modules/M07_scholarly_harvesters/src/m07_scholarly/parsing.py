import html
import re
from collections.abc import Sequence

from m02_runtime.contracts import JsonValue, LogValue
from m06_harvest_core.contracts import DiscoveredCandidate, ProviderResponseInvalid

TAG_PATTERN: re.Pattern[str] = re.compile(r"<[^>]+>")
WHITESPACE_PATTERN: re.Pattern[str] = re.compile(r"\s+")
YEAR_PATTERN: re.Pattern[str] = re.compile(r"\b(1[5-9]\d{2}|20\d{2}|2100)\b")
DOI_PREFIX_PATTERN: re.Pattern[str] = re.compile(
    r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE
)
ARXIV_PREFIX_PATTERN: re.Pattern[str] = re.compile(
    r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:\s*)", re.IGNORECASE
)
MIN_VALID_YEAR: int = 1500
MAX_VALID_YEAR: int = 2100
ISBN_STRIP_PATTERN: re.Pattern[str] = re.compile(r"[\s-]")
ISBN13_PATTERN: re.Pattern[str] = re.compile(r"^97[89]\d{10}$")
ISBN10_PATTERN: re.Pattern[str] = re.compile(r"^\d{9}[\dX]$")
ISBN13_LENGTH: int = 13


def clean_plain_text(raw_text: str | None) -> str:
    if not raw_text:
        return ""
    stripped = TAG_PATTERN.sub(" ", raw_text)
    unescaped = html.unescape(stripped)
    return WHITESPACE_PATTERN.sub(" ", unescaped).strip()


def normalize_doi(raw_doi: str | None) -> str | None:
    if not raw_doi:
        return None
    cleaned = DOI_PREFIX_PATTERN.sub("", raw_doi.strip()).strip().lower()
    return cleaned if cleaned else None


def normalize_arxiv_id(raw_arxiv: str | None) -> str | None:
    if not raw_arxiv:
        return None
    cleaned = ARXIV_PREFIX_PATTERN.sub("", raw_arxiv.strip()).strip()
    if cleaned.lower().endswith(".pdf"):
        cleaned = cleaned[:-4]
    return cleaned if cleaned else None


def normalize_isbn(raw_isbn: str | None) -> str | None:
    if not raw_isbn:
        return None
    cleaned = ISBN_STRIP_PATTERN.sub("", raw_isbn).upper()
    if ISBN13_PATTERN.match(cleaned) or ISBN10_PATTERN.match(cleaned):
        return cleaned
    return None


def preferred_isbn(raw_values: Sequence[str | None]) -> str | None:
    valid = [item for raw in raw_values if (item := normalize_isbn(raw)) is not None]
    thirteen = [item for item in valid if len(item) == ISBN13_LENGTH]
    if thirteen:
        return thirteen[0]
    return valid[0] if valid else None


def normalize_pmc_id(raw_pmc: str | None) -> str | None:
    if not raw_pmc:
        return None
    digits = raw_pmc.strip().upper().removeprefix("PMC").strip()
    return f"PMC{digits}" if digits and digits.isdigit() else None


def search_log_payload(
    provider_name: str, results: Sequence[DiscoveredCandidate]
) -> dict[str, LogValue]:
    return {
        "provider": provider_name,
        "candidate_count": len(results),
        "with_doi_count": sum(1 for item in results if item.doi is not None),
        "with_isbn_count": sum(1 for item in results if item.isbn is not None),
        "with_open_url_count": sum(1 for item in results if item.open_download_urls),
    }


def extract_year(raw_value: object) -> int | None:
    if isinstance(raw_value, bool):
        return None
    if isinstance(raw_value, int):
        return raw_value if MIN_VALID_YEAR <= raw_value <= MAX_VALID_YEAR else None
    if isinstance(raw_value, str):
        match = YEAR_PATTERN.search(raw_value)
        if match is not None:
            return int(match.group(1))
    return None


def is_http_url(raw_url: str | None) -> bool:
    if not raw_url:
        return False
    lowered = raw_url.strip().lower()
    return lowered.startswith(("http://", "https://"))


def dedupe_http_urls(urls: Sequence[str | None]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for raw_url in urls:
        if raw_url is None:
            continue
        cleaned = raw_url.strip()
        if not is_http_url(cleaned) or cleaned in seen:
            continue
        seen.add(cleaned)
        ordered.append(cleaned)
    return tuple(ordered)


def collect_round_robin(
    buckets: Sequence[Sequence[DiscoveredCandidate]], limit: int
) -> tuple[DiscoveredCandidate, ...]:
    if limit <= 0 or not buckets:
        return ()
    selected: list[DiscoveredCandidate] = []
    max_depth = max((len(bucket) for bucket in buckets), default=0)
    for position in range(max_depth):
        for bucket in buckets:
            if position < len(bucket):
                selected.append(bucket[position])
                if len(selected) >= limit:
                    return tuple(selected)
    return tuple(selected)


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


def string_value(value: JsonValue) -> str | None:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    return None


def mapping_value(value: JsonValue) -> dict[str, JsonValue] | None:
    return value if isinstance(value, dict) else None


def list_value(value: JsonValue) -> list[JsonValue]:
    return value if isinstance(value, list) else []
