from typing import override
from urllib.parse import quote

from m02_runtime.api import RunLogger
from m02_runtime.contracts import JsonValue, LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
    ProviderHttpError,
    ProviderResponseInvalid,
)
from m08_books_archives.languages import (
    internet_archive_language_clause,
    resolve_record_languages,
)
from m08_books_archives.parsing import (
    clean_plain_text,
    first_string,
    first_year,
    mapping_value,
    normalize_search_term,
    preferred_isbn,
    query_normalization_log_payload,
    require_json_list,
    require_json_object,
    require_json_object_field,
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

ARCHIVE_SEARCH_URL: str = "https://archive.org/advancedsearch.php"
ARCHIVE_METADATA_URL: str = "https://archive.org/metadata"
ARCHIVE_DOWNLOAD_URL: str = "https://archive.org/download"
ARCHIVE_DETAILS_URL: str = "https://archive.org/details"
ARCHIVE_PROVIDER_NAME: str = "internet_archive"
ARCHIVE_PRIORITY_RANK: int = 9
ARCHIVE_FIELDS: str = "identifier,title,creator,date,language,licenseurl,description,isbn"
ARCHIVE_SORT_ORDER: str = "downloads desc"
ARCHIVE_OUTPUT_FORMAT: str = "json"
PLAIN_TEXT_FORMATS: frozenset[str] = frozenset({"djvutxt", "text", "txt", "plain text"})
PROTECTED_FORMAT_WORDS: frozenset[str] = frozenset({"encrypted", "lcp", "acs", "drm"})
PDF_FORMAT_RANK: int = 0
EPUB_FORMAT_RANK: int = 1
TEXT_FORMAT_RANK: int = 2


def archive_search_request(
    term: str, language: LanguageCode | None, limit: int
) -> tuple[str, dict[str, str]]:
    cleaned = normalize_search_term(term)
    if language is not None:
        language_clause = internet_archive_language_clause(language)
        clauses = f"({cleaned}) AND mediatype:texts AND {language_clause}"
    else:
        clauses = f"({cleaned}) AND mediatype:texts"
    params = {
        "q": clauses,
        "fl[]": ARCHIVE_FIELDS,
        "sort[]": ARCHIVE_SORT_ORDER,
        "rows": str(limit),
        "output": ARCHIVE_OUTPUT_FORMAT,
    }
    return (ARCHIVE_SEARCH_URL, params)


def archive_metadata_url(identifier: str) -> str:
    return f"{ARCHIVE_METADATA_URL}/{quote(identifier, safe='')}"


def _download_format_rank(file_format: str) -> int | None:
    lowered = file_format.strip().lower()
    if PROTECTED_FORMAT_WORDS & frozenset(lowered.split()):
        return None
    if "pdf" in lowered:
        return PDF_FORMAT_RANK
    if "epub" in lowered:
        return EPUB_FORMAT_RANK
    return TEXT_FORMAT_RANK if lowered in PLAIN_TEXT_FORMATS else None


def is_allowed_download_format(file_format: str) -> bool:
    return _download_format_rank(file_format) is not None


def _is_private(record: dict[str, JsonValue]) -> bool:
    flag = record.get("private")
    if isinstance(flag, str):
        return flag.strip().lower() == "true"
    return flag is True


def _archive_files(metadata: dict[str, JsonValue]) -> list[JsonValue]:
    raw_files = metadata.get("files")
    if raw_files is None:
        return []
    return require_json_list(raw_files, ARCHIVE_PROVIDER_NAME, "files")


def _archive_file_link(identifier: str, entry: JsonValue) -> tuple[int, str] | None:
    record = mapping_value(entry)
    if record is None or _is_private(record):
        return None
    raw_name = string_value(record.get("name"))
    rank = _download_format_rank(string_value(record.get("format")) or "")
    file_name = raw_name.lstrip("/") if raw_name else ""
    if not file_name or rank is None:
        return None
    link = f"{ARCHIVE_DOWNLOAD_URL}/{quote(identifier, safe='')}/{quote(file_name)}"
    return (rank, link)


def archive_download_links(identifier: str, metadata: dict[str, JsonValue]) -> tuple[str, ...]:
    ranked: dict[str, int] = {}
    for entry in _archive_files(metadata):
        parsed = _archive_file_link(identifier, entry)
        if parsed is None:
            continue
        rank, link = parsed
        if link not in ranked or rank < ranked[link]:
            ranked[link] = rank
    return tuple(sorted(ranked, key=ranked.__getitem__))


def archive_isbn(
    item: dict[str, JsonValue], metadata: dict[str, JsonValue] | None = None
) -> str | None:
    inner = mapping_value(metadata.get("metadata")) if metadata is not None else None
    raw_values = (
        *(string_list(inner.get("isbn")) if inner is not None else ()),
        *string_list(item.get("isbn")),
    )
    return preferred_isbn(raw_values)


def parse_archive_item(
    item: dict[str, JsonValue],
    download_links: tuple[str, ...],
    query_language: LanguageCode | None,
    metadata: dict[str, JsonValue] | None = None,
) -> DiscoveredCandidate | None:
    identifier = string_value(item.get("identifier"))
    title = clean_plain_text(first_string(item.get("title")))
    if identifier is None or not title:
        return None
    language, from_record = resolve_record_languages(
        string_list(item.get("language")), query_language
    )
    descriptions = string_list(item.get("description"))
    return DiscoveredCandidate(
        provider_name=ARCHIVE_PROVIDER_NAME,
        provider_priority_rank=ARCHIVE_PRIORITY_RANK,
        source_kind="book",
        title=title,
        authors=tuple(
            name
            for name in (clean_plain_text(raw) for raw in string_list(item.get("creator")))
            if name
        ),
        publication_year=first_year(item.get("date")),
        doi=None,
        isbn=archive_isbn(item, metadata),
        arxiv_id=None,
        landing_url=f"{ARCHIVE_DETAILS_URL}/{quote(identifier, safe='')}",
        open_download_urls=download_links,
        abstract_or_snippet=clean_plain_text(descriptions[0]) if descriptions else "",
        license_label=first_string(item.get("licenseurl")),
        language=language,
        language_from_record=from_record,
    )


class InternetArchiveProvider(HarvestProvider):
    def __init__(self, logger: RunLogger) -> None:
        self._logger = logger

    @property
    @override
    def name(self) -> str:
        return ARCHIVE_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("book",)

    @property
    @override
    def priority_rank(self) -> int:
        return ARCHIVE_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        limit = query.max_candidates_per_provider_language
        results = TermIsolation(MODULE_ID, ARCHIVE_PROVIDER_NAME, self._logger).harvest(
            book_language_terms(query),
            limit,
            lambda term, language: self._search_term(term, language, limit, http),
        )
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            search_log_payload(ARCHIVE_PROVIDER_NAME, results),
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
                    ARCHIVE_PROVIDER_NAME,
                    language or CANONICAL_LANGUAGE_LABEL,
                    len(raw_collapsed),
                    len(normalized),
                ),
            )
        url, params = archive_search_request(normalized, language, limit)
        payload = require_json_object(http.get_json(url, params), ARCHIVE_PROVIDER_NAME)
        response = require_json_object_field(payload, ARCHIVE_PROVIDER_NAME, "response")
        items = require_json_list(response.get("docs"), ARCHIVE_PROVIDER_NAME, "response.docs")
        found: list[DiscoveredCandidate] = []
        for raw_item in items:
            if len(found) >= limit:
                break
            candidate = self._harvest_item(mapping_value(raw_item), language, http)
            if candidate is not None:
                found.append(candidate)
        return tuple(found)

    def _harvest_item(
        self,
        item: dict[str, JsonValue] | None,
        language: LanguageCode | None,
        http: PoliteHttpClient,
    ) -> DiscoveredCandidate | None:
        if item is None or parse_archive_item(item, (), language) is None:
            return None
        identifier = string_value(item.get("identifier")) or ""
        try:
            metadata = require_json_object(
                http.get_json(archive_metadata_url(identifier), {}), ARCHIVE_PROVIDER_NAME
            )
            links = archive_download_links(identifier, metadata)
        except (ProviderHttpError, ProviderResponseInvalid) as error:
            self._logger.event(
                MODULE_ID,
                "WARNING",
                "archive_item_skipped",
                {"identifier": identifier, "reason": type(error).__name__},
            )
            return None
        return parse_archive_item(item, links, language, metadata=metadata)
