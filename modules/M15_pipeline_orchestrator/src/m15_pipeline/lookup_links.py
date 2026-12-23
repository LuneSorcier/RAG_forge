import re
from dataclasses import dataclass
from types import MappingProxyType
from urllib.parse import quote, quote_plus, urlsplit

from m02_runtime.contracts import SourceKind

ISBN_NOISE: re.Pattern[str] = re.compile(r"[\s\-\u2010-\u2015]+")
ISBN10_PATTERN: re.Pattern[str] = re.compile(r"[0-9]{9}[0-9X]")
ISBN13_PATTERN: re.Pattern[str] = re.compile(r"97[89][0-9]{10}")
DOI_PREFIX_PATTERN: re.Pattern[str] = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)")
DOI_PATTERN: re.Pattern[str] = re.compile(r"10\.[0-9]{4,9}/\S+")
WEB_ADDRESS_PATTERN: re.Pattern[str] = re.compile(r"https?://[^\s<>\"]+")
WEB_SCHEMES: frozenset[str] = frozenset({"http", "https"})
DOI_SAFE_CHARACTERS: str = "/:;().-_"
WORLDCAT_SEARCH: str = "https://search.worldcat.org/search?q="
OPEN_LIBRARY_SEARCH: str = "https://openlibrary.org/search?q="
GOOGLE_BOOKS_SEARCH: str = "https://www.google.com/search?tbm=bks&q="
FALLBACK_SEARCH: MappingProxyType[SourceKind, str] = MappingProxyType(
    {
        "academic_paper": "https://scholar.google.com/scholar?q=",
        "web_community": "https://www.google.com/search?q=",
        "web_page": "https://www.google.com/search?q=",
    }
)


@dataclass(frozen=True)
class WorkIdentity:
    title: str
    source_kind: SourceKind
    authors: tuple[str, ...] = ()
    isbn: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    urls: tuple[str, ...] = ()


def _check_digit_13(first_twelve: str) -> str:
    total = sum(int(char) * (3 if index % 2 else 1) for index, char in enumerate(first_twelve))
    return str((10 - total % 10) % 10)


def _isbn10_is_sound(digits: str) -> bool:
    values = (10 if char == "X" else int(char) for char in digits)
    return sum(value * (10 - index) for index, value in enumerate(values)) % 11 == 0


def valid_isbn(raw: str | None) -> str | None:
    cleaned = ISBN_NOISE.sub("", raw or "").upper()
    if ISBN10_PATTERN.fullmatch(cleaned) and _isbn10_is_sound(cleaned):
        first_twelve = f"978{cleaned[:9]}"
        return f"{first_twelve}{_check_digit_13(first_twelve)}"
    if ISBN13_PATTERN.fullmatch(cleaned) and _check_digit_13(cleaned[:12]) == cleaned[12]:
        return cleaned
    return None


def valid_doi(raw: str | None) -> str | None:
    cleaned = DOI_PREFIX_PATTERN.sub("", (raw or "").strip().lower())
    return cleaned if DOI_PATTERN.fullmatch(cleaned) else None


def _is_web_address(url: str) -> bool:
    if WEB_ADDRESS_PATTERN.fullmatch(url) is None:
        return False
    try:
        parts = urlsplit(url)
        return parts.scheme in WEB_SCHEMES and bool(parts.hostname) and parts.port != 0
    except ValueError:
        return False


def _book_links(work: WorkIdentity) -> tuple[str, ...]:
    isbn = valid_isbn(work.isbn)
    if isbn is not None:
        return (
            f"https://search.worldcat.org/isbn/{isbn}",
            f"https://openlibrary.org/isbn/{isbn}",
            f"https://books.google.com/books?vid=ISBN{isbn}",
        )
    if work.source_kind != "book":
        return ()
    terms = _search_terms(work)
    searches = (WORLDCAT_SEARCH, OPEN_LIBRARY_SEARCH, GOOGLE_BOOKS_SEARCH)
    return tuple(f"{address}{terms}" for address in searches)


def _search_terms(work: WorkIdentity) -> str:
    return quote_plus(" ".join((work.title, *work.authors[:1])))


def lookup_links(work: WorkIdentity) -> tuple[str, ...]:
    links = list(_book_links(work))
    doi = valid_doi(work.doi)
    if doi is not None:
        links.append(f"https://doi.org/{quote(doi, safe=DOI_SAFE_CHARACTERS)}")
    if work.arxiv_id:
        links.append(f"https://arxiv.org/abs/{quote(work.arxiv_id, safe='/.')}")
    links.extend(url for url in work.urls if _is_web_address(url))
    if not links:
        links.append(f"{FALLBACK_SEARCH[work.source_kind]}{_search_terms(work)}")
    return tuple(dict.fromkeys(links))
