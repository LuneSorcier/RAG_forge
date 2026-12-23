from typing import override

from m02_runtime.api import RunLogger
from m02_runtime.contracts import JsonValue, LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
    ProviderResponseInvalid,
)
from m08_books_archives.languages import resolve_record_languages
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
from m08_books_archives.providers_open_library import MODULE_ID
from m08_books_archives.term_isolation import (
    CANONICAL_LANGUAGE_LABEL,
    TermIsolation,
    book_language_terms,
)
from m08_books_archives.urls import dedupe_http_urls

GOOGLE_BOOKS_SEARCH_URL: str = "https://www.googleapis.com/books/v1/volumes"
GOOGLE_BOOKS_PROVIDER_NAME: str = "google_books"
GOOGLE_BOOKS_PRIORITY_RANK: int = 10
GOOGLE_BOOKS_MAX_RESULTS: int = 40
GOOGLE_ISBN_TYPES: frozenset[str] = frozenset({"ISBN_13", "ISBN_10"})


def google_books_request(
    term: str, language: LanguageCode | None, limit: int
) -> tuple[str, dict[str, str]]:
    cleaned = normalize_search_term(term)
    capped = max(1, min(limit, GOOGLE_BOOKS_MAX_RESULTS))
    params: dict[str, str] = {"q": cleaned, "maxResults": str(capped)}
    if language is not None:
        params["langRestrict"] = language
    return (GOOGLE_BOOKS_SEARCH_URL, params)


def _google_books_title(volume_info: dict[str, JsonValue]) -> str:
    title = clean_plain_text(string_value(volume_info.get("title")))
    subtitle = clean_plain_text(string_value(volume_info.get("subtitle")))
    return f"{title}: {subtitle}" if title and subtitle else title


def _google_books_authors(volume_info: dict[str, JsonValue]) -> tuple[str, ...]:
    cleaned = (clean_plain_text(name) for name in string_list(volume_info.get("authors")))
    return tuple(name for name in cleaned if name)


def _google_books_isbn(volume_info: dict[str, JsonValue]) -> str | None:
    raw_identifiers = volume_info.get("industryIdentifiers")
    if not isinstance(raw_identifiers, list):
        return None
    collected: list[str] = []
    for entry in raw_identifiers:
        record = mapping_value(entry)
        if record is None:
            continue
        id_type = string_value(record.get("type"))
        identifier = string_value(record.get("identifier"))
        if identifier is None:
            continue
        if id_type is None or id_type.upper() in GOOGLE_ISBN_TYPES:
            collected.append(identifier)
    return preferred_isbn(collected)


def _google_books_landing(volume_info: dict[str, JsonValue]) -> str | None:
    urls = dedupe_http_urls(
        (
            string_value(volume_info.get("infoLink")),
            string_value(volume_info.get("canonicalVolumeLink")),
        )
    )
    return urls[0] if urls else None


def _google_books_snippet(item: dict[str, JsonValue], volume_info: dict[str, JsonValue]) -> str:
    description = clean_plain_text(string_value(volume_info.get("description")))
    if description:
        return description
    search_info = mapping_value(item.get("searchInfo"))
    if search_info is None:
        return ""
    return clean_plain_text(string_value(search_info.get("textSnippet")))


def _google_books_download_urls(item: dict[str, JsonValue]) -> tuple[str, ...]:
    access_info = mapping_value(item.get("accessInfo"))
    if access_info is None:
        return ()
    links: list[str | None] = []
    for key in ("pdf", "epub"):
        format_info = mapping_value(access_info.get(key))
        if format_info is None or format_info.get("isAvailable") is False:
            continue
        links.append(string_value(format_info.get("downloadLink")))
    return dedupe_http_urls(links)


def _extract_volume_items(payload: dict[str, JsonValue]) -> list[JsonValue]:
    if "items" in payload and payload["items"] is not None:
        return require_json_list(payload["items"], GOOGLE_BOOKS_PROVIDER_NAME, "items")
    total_items = payload.get("totalItems")
    if isinstance(total_items, int) and not isinstance(total_items, bool):
        return []
    message = f"{GOOGLE_BOOKS_PROVIDER_NAME} payload field 'items' is missing"
    raise ProviderResponseInvalid(message)


def parse_google_books_volume(
    raw_item: JsonValue, query_language: LanguageCode | None
) -> DiscoveredCandidate | None:
    item = mapping_value(raw_item)
    if item is None:
        return None
    volume_info = mapping_value(item.get("volumeInfo"))
    if volume_info is None:
        return None
    title = _google_books_title(volume_info)
    landing_url = _google_books_landing(volume_info)
    if not title or landing_url is None:
        return None
    language, from_record = resolve_record_languages(
        string_list(volume_info.get("language")), query_language
    )
    return DiscoveredCandidate(
        provider_name=GOOGLE_BOOKS_PROVIDER_NAME,
        provider_priority_rank=GOOGLE_BOOKS_PRIORITY_RANK,
        source_kind="book",
        title=title,
        authors=_google_books_authors(volume_info),
        publication_year=extract_year(volume_info.get("publishedDate")),
        doi=None,
        isbn=_google_books_isbn(volume_info),
        arxiv_id=None,
        landing_url=landing_url,
        open_download_urls=_google_books_download_urls(item),
        abstract_or_snippet=_google_books_snippet(item, volume_info),
        license_label=None,
        language=language,
        language_from_record=from_record,
    )


class GoogleBooksProvider(HarvestProvider):
    def __init__(self, logger: RunLogger) -> None:
        self._logger = logger

    @property
    @override
    def name(self) -> str:
        return GOOGLE_BOOKS_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("book",)

    @property
    @override
    def priority_rank(self) -> int:
        return GOOGLE_BOOKS_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        limit = query.max_candidates_per_provider_language
        results = TermIsolation(MODULE_ID, GOOGLE_BOOKS_PROVIDER_NAME, self._logger).harvest(
            book_language_terms(query),
            limit,
            lambda term, language: self._search_term(term, language, limit, http),
        )
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            search_log_payload(GOOGLE_BOOKS_PROVIDER_NAME, results),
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
                    GOOGLE_BOOKS_PROVIDER_NAME,
                    language or CANONICAL_LANGUAGE_LABEL,
                    len(raw_collapsed),
                    len(normalized),
                ),
            )
        url, params = google_books_request(normalized, language, limit)
        payload = require_json_object(http.get_json(url, params), GOOGLE_BOOKS_PROVIDER_NAME)
        items = _extract_volume_items(payload)
        parsed = [parse_google_books_volume(item, language) for item in items]
        return tuple(item for item in parsed if item is not None)[:limit]
