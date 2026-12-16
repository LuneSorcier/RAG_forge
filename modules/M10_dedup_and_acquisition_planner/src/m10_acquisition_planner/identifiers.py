import re
from collections.abc import Iterable
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

DOI_PREFIXES: tuple[str, ...] = (
    "https://doi.org/",
    "http://doi.org/",
    "https://dx.doi.org/",
    "http://dx.doi.org/",
    "doi:",
)
ARXIV_PREFIX: str = "arxiv:"
ARXIV_VERSION: re.Pattern[str] = re.compile(r"v\d+$", re.IGNORECASE)
ISBN_NOISE: re.Pattern[str] = re.compile(r"[^0-9Xx]")
ISBN10_LENGTH: int = 10
ISBN13_LENGTH: int = 13
HOST_PREFIXES: tuple[str, ...] = ("www.", "m.")
TRACKING_QUERY_PARAMS: frozenset[str] = frozenset(
    {"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "source", "si"}
)
TRACKING_QUERY_PREFIX: str = "utm_"
DIRECT_DOCUMENT_PATH_MARKERS: tuple[str, ...] = ("/pdf/", "/bitstreams/", "/download/")
REDIRECTOR_HOSTS: frozenset[str] = frozenset({"doi.org", "dx.doi.org", "linkinghub.elsevier.com"})
TIER_DIRECT_DOCUMENT: int = 0
TIER_OPEN_OR_REPOSITORY: int = 1
TIER_REDIRECTOR: int = 2
DOI_RESOLVER_HOSTS: frozenset[str] = frozenset({"doi.org", "dx.doi.org"})
ARXIV_HOSTS: frozenset[str] = frozenset({"arxiv.org", "export.arxiv.org"})
HTTP_SCHEMES: frozenset[str] = frozenset({"http", "https"})
DOI_CORE_PATTERN: re.Pattern[str] = re.compile(r"^10\.\d{4,9}/[^\s?#]+$")
URL_DOI_PATH_PATTERN: re.Pattern[str] = re.compile(
    r"/doi/(?:(?:abs|full|pdf|epdf|pdfdirect)/)?(10\.\d{4,9}/[^\s?#]+)",
    re.IGNORECASE,
)
ARXIV_URL_PATH_PATTERN: re.Pattern[str] = re.compile(
    r"^/(?:abs|pdf)/((?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z-]+)?/\d{7})(?:v\d+)?)(?:\.pdf)?$",
    re.IGNORECASE,
)


def normalize_doi(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = raw.strip().lower()
    for prefix in DOI_PREFIXES:
        if value.startswith(prefix):
            value = value.removeprefix(prefix).strip()
            break
    return value or None


def _isbn13_check_digit(first_twelve: str) -> str:
    total = sum(
        int(digit) * (1 if index % 2 == 0 else 3) for index, digit in enumerate(first_twelve)
    )
    return str((10 - total % 10) % 10)


def normalize_isbn(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = ISBN_NOISE.sub("", raw).upper()
    if len(cleaned) == ISBN13_LENGTH and cleaned.isdigit():
        return cleaned
    if len(cleaned) == ISBN10_LENGTH and cleaned[:9].isdigit():
        first_twelve = "978" + cleaned[:9]
        return first_twelve + _isbn13_check_digit(first_twelve)
    return None


def normalize_arxiv(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = raw.strip()
    if value.lower().startswith(ARXIV_PREFIX):
        value = value[len(ARXIV_PREFIX) :].strip()
    return ARXIV_VERSION.sub("", value) or None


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
        return normalize_doi(candidate) if DOI_CORE_PATTERN.fullmatch(candidate) else None
    match = URL_DOI_PATH_PATTERN.search(path)
    return normalize_doi(match.group(1).rstrip("/")) if match is not None else None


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
    return normalize_arxiv(match.group(1)) if match is not None else None


def _is_tracking_param(key: str) -> bool:
    lowered = key.lower()
    return lowered.startswith(TRACKING_QUERY_PREFIX) or lowered in TRACKING_QUERY_PARAMS


def _clean_query(raw_query: str) -> str:
    if not raw_query:
        return ""
    kept = sorted(
        (key, value)
        for key, value in parse_qsl(raw_query, keep_blank_values=True)
        if not _is_tracking_param(key)
    )
    return urlencode(kept)


def url_fingerprint(landing_url: str) -> str | None:
    try:
        parts = urlsplit(landing_url.strip())
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if not host:
        return None
    for prefix in HOST_PREFIXES:
        if host.startswith(prefix):
            host = host.removeprefix(prefix)
            break
    path = unquote(parts.path).rstrip("/")
    query = _clean_query(parts.query)
    return f"{host}{path}?{query}" if query else host + path


def is_pdf_link(url: str) -> bool:
    try:
        path = urlsplit(url).path.lower()
    except ValueError:
        return False
    return path.endswith(".pdf") or any(marker in path for marker in DIRECT_DOCUMENT_PATH_MARKERS)


def is_redirector_link(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return host in REDIRECTOR_HOSTS


def _link_tier(url: str) -> int:
    if is_redirector_link(url):
        return TIER_REDIRECTOR
    if is_pdf_link(url):
        return TIER_DIRECT_DOCUMENT
    return TIER_OPEN_OR_REPOSITORY


def ordered_links(urls: Iterable[str]) -> tuple[str, ...]:
    unique = dict.fromkeys(stripped for url in urls if (stripped := url.strip()))
    return tuple(sorted(unique, key=_link_tier))
