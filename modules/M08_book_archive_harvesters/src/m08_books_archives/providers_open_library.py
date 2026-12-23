import re
from collections.abc import Sequence
from typing import override
from urllib.parse import quote

from m02_runtime.api import RunLogger
from m02_runtime.contracts import JsonValue, LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
)
from m08_books_archives.languages import open_library_language_clause, resolve_record_languages
from m08_books_archives.parsing import (
    clean_plain_text,
    extract_year,
    mapping_value,
    normalize_search_term,
    preferred_isbn,
    query_normalization_log_payload,
    require_json_list,
    require_json_object,
    search_log_payload,
    string_list,
    string_value,
)
from m08_books_archives.term_isolation import (
    CANONICAL_LANGUAGE_LABEL,
    TermIsolation,
    book_language_terms,
)

MODULE_ID: str = "M08"
OPEN_LIBRARY_SEARCH_URL: str = "https://openlibrary.org/search.json"
OPEN_LIBRARY_BASE_URL: str = "https://openlibrary.org"
OPEN_LIBRARY_PROVIDER_NAME: str = "open_library"
OPEN_LIBRARY_PRIORITY_RANK: int = 8
OPEN_LIBRARY_FIELDS: str = (
    "key,title,subtitle,author_name,first_publish_year,isbn,language,"
    "ebook_access,first_sentence,ia,edition_count,ratings_average"
)
ARCHIVE_DOWNLOAD_URL: str = "https://archive.org/download"
ARCHIVE_DETAILS_URL: str = "https://archive.org/details"
ARCHIVE_ID_PATTERN: re.Pattern[str] = re.compile(r"^[A-Za-z0-9._-]+$")
DISALLOWED_IA_IDS: frozenset[str] = frozenset({".", ".."})
MAX_OPEN_LIBRARY_IA_IDS: int = 3


def open_library_request(
    term: str, language: LanguageCode | None, limit: int
) -> tuple[str, dict[str, str]]:
    cleaned = normalize_search_term(term)
    query_text = (
        f"({cleaned}) {open_library_language_clause(language)}"
        if language is not None
        else f"({cleaned})"
    )
    params = {"q": query_text, "fields": OPEN_LIBRARY_FIELDS, "limit": str(limit)}
    return (OPEN_LIBRARY_SEARCH_URL, params)


def _edition_count(raw_document: JsonValue) -> int:
    document = mapping_value(raw_document)
    if document is None:
        return 0
    raw_count = document.get("edition_count")
    if isinstance(raw_count, bool) or not isinstance(raw_count, int):
        return 0
    return max(raw_count, 0)


def _edition_sort_key(raw_document: JsonValue) -> int:
    return -_edition_count(raw_document)


def rank_open_library_documents(documents: Sequence[JsonValue]) -> tuple[JsonValue, ...]:
    return tuple(sorted(documents, key=_edition_sort_key))


def _open_library_title(document: dict[str, JsonValue]) -> str:
    title = clean_plain_text(string_value(document.get("title")))
    subtitle = clean_plain_text(string_value(document.get("subtitle")))
    return f"{title}: {subtitle}" if title and subtitle else title


def _open_library_landing(document: dict[str, JsonValue]) -> str | None:
    work_key = string_value(document.get("key"))
    if work_key is None or not work_key.startswith("/"):
        return None
    return f"{OPEN_LIBRARY_BASE_URL}{work_key}"


def _open_library_snippet(document: dict[str, JsonValue]) -> str:
    sentences = string_list(document.get("first_sentence"))
    return clean_plain_text(sentences[0]) if sentences else ""


def _clean_authors(raw_names: tuple[str, ...]) -> tuple[str, ...]:
    cleaned = (clean_plain_text(name) for name in raw_names)
    return tuple(name for name in cleaned if name)


def _valid_ia_ids(document: dict[str, JsonValue]) -> tuple[str, ...]:
    if string_value(document.get("ebook_access")) != "public":
        return ()
    unique: list[str] = []
    for raw_id in string_list(document.get("ia")):
        if raw_id in DISALLOWED_IA_IDS or not ARCHIVE_ID_PATTERN.match(raw_id):
            continue
        if raw_id not in unique:
            unique.append(raw_id)
        if len(unique) >= MAX_OPEN_LIBRARY_IA_IDS:
            break
    return tuple(unique)


def _open_library_download_urls(document: dict[str, JsonValue]) -> tuple[str, ...]:
    identifiers = _valid_ia_ids(document)
    pdf_urls = tuple(
        f"{ARCHIVE_DOWNLOAD_URL}/{quote(item, safe='')}/{quote(item, safe='')}.pdf"
        for item in identifiers
    )
    detail_urls = tuple(f"{ARCHIVE_DETAILS_URL}/{quote(item, safe='')}" for item in identifiers)
    return (*pdf_urls, *detail_urls)


def parse_open_library_document(
    raw_document: JsonValue, query_language: LanguageCode | None
) -> DiscoveredCandidate | None:
    document = mapping_value(raw_document)
    if document is None:
        return None
    title = _open_library_title(document)
    landing_url = _open_library_landing(document)
    if not title or landing_url is None:
        return None
    language, from_record = resolve_record_languages(
        string_list(document.get("language")), query_language
    )
    return DiscoveredCandidate(
        provider_name=OPEN_LIBRARY_PROVIDER_NAME,
        provider_priority_rank=OPEN_LIBRARY_PRIORITY_RANK,
        source_kind="book",
        title=title,
        authors=_clean_authors(string_list(document.get("author_name"))),
        publication_year=extract_year(document.get("first_publish_year")),
        doi=None,
        isbn=preferred_isbn(string_list(document.get("isbn"))),
        arxiv_id=None,
        landing_url=landing_url,
        open_download_urls=_open_library_download_urls(document),
        abstract_or_snippet=_open_library_snippet(document),
        license_label=None,
        language=language,
        language_from_record=from_record,
    )


class OpenLibraryProvider(HarvestProvider):
    def __init__(self, logger: RunLogger) -> None:
        self._logger = logger

    @property
    @override
    def name(self) -> str:
        return OPEN_LIBRARY_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("book",)

    @property
    @override
    def priority_rank(self) -> int:
        return OPEN_LIBRARY_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        limit = query.max_candidates_per_provider_language
        results = TermIsolation(MODULE_ID, OPEN_LIBRARY_PROVIDER_NAME, self._logger).harvest(
            book_language_terms(query),
            limit,
            lambda term, language: self._search_term(term, language, limit, http),
        )
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            search_log_payload(OPEN_LIBRARY_PROVIDER_NAME, results),
        )
        return results

    def _search_term(
        self, term: str, language: LanguageCode | None, limit: int, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        raw_collapsed = " ".join(term.split())
        normalized = normalize_search_term(term)
        if normalized != raw_collapsed:
            self._logger.event(
                MODULE_ID,
                "INFO",
                "query_term_normalized",
                query_normalization_log_payload(
                    OPEN_LIBRARY_PROVIDER_NAME,
                    language or CANONICAL_LANGUAGE_LABEL,
                    len(raw_collapsed),
                    len(normalized),
                ),
            )
        url, params = open_library_request(normalized, language, limit)
        payload = require_json_object(http.get_json(url, params), OPEN_LIBRARY_PROVIDER_NAME)
        documents = require_json_list(payload.get("docs"), OPEN_LIBRARY_PROVIDER_NAME, "docs")
        ranked = rank_open_library_documents(documents)
        parsed = [parse_open_library_document(item, language) for item in ranked]
        return tuple(item for item in parsed if item is not None)
