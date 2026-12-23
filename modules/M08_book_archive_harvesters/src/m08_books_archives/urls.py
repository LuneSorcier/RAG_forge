import re
from collections.abc import Sequence

DOI_PREFIX_PATTERN: re.Pattern[str] = re.compile(
    r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE
)
DOI_BODY_PATTERN: re.Pattern[str] = re.compile(r"^10\.\d{4,9}/\S+$")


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


def normalize_doi(raw_doi: str | None) -> str | None:
    if not raw_doi:
        return None
    cleaned = DOI_PREFIX_PATTERN.sub("", raw_doi.strip()).strip().lower()
    if not DOI_BODY_PATTERN.match(cleaned):
        return None
    return cleaned
