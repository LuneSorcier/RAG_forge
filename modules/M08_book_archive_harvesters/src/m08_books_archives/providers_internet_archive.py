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
from m08_books_archives.languages import (
    internet_archive_language_clause,
    resolve_record_languages,
)
from m08_books_archives.parsing import (
    clean_plain_text,
    collect_round_robin,
    extract_year,
    mapping_value,
    require_json_list,
    require_json_object,
    string_list,
    string_value,
)
from m08_books_archives.providers_open_library import MODULE_ID

ARCHIVE_SEARCH_URL: str = "https://archive.org/services/search/v1/scrape"
ARCHIVE_METADATA_URL: str = "https://archive.org/metadata"
ARCHIVE_DOWNLOAD_URL: str = "https://archive.org/download"
ARCHIVE_DETAILS_URL: str = "https://archive.org/details"
ARCHIVE_PROVIDER_NAME: str = "internet_archive"
ARCHIVE_PRIORITY_RANK: int = 9
ARCHIVE_SCRAPE_MIN_COUNT: int = 100
ARCHIVE_FIELDS: str = "identifier,title,creator,date,language,licenseurl,description"
PLAIN_TEXT_FORMATS: frozenset[str] = frozenset({"djvutxt", "text", "txt", "plain text"})


def archive_search_request(
    term: str, language: LanguageCode, limit: int
) -> tuple[str, dict[str, str]]:
    language_clause = internet_archive_language_clause(language)
    clauses = f"({term.strip()}) AND mediatype:texts AND {language_clause}"
    count = max(limit, ARCHIVE_SCRAPE_MIN_COUNT)
    params = {"q": clauses, "fields": ARCHIVE_FIELDS, "count": str(count)}
    return (ARCHIVE_SEARCH_URL, params)


def archive_metadata_url(identifier: str) -> str:
    return f"{ARCHIVE_METADATA_URL}/{quote(identifier, safe='')}"


def is_allowed_download_format(file_format: str) -> bool:
    lowered = file_format.strip().lower()
    return "pdf" in lowered or "epub" in lowered or lowered in PLAIN_TEXT_FORMATS


def archive_download_links(identifier: str, metadata: dict[str, JsonValue]) -> tuple[str, ...]:
    links: list[str] = []
    for entry in require_json_list(metadata.get("files"), ARCHIVE_PROVIDER_NAME, "files"):
        record = mapping_value(entry)
        if record is None:
            continue
        file_name = string_value(record.get("name"))
        file_format = string_value(record.get("format")) or ""
        if file_name is None or not is_allowed_download_format(file_format):
            continue
        link = f"{ARCHIVE_DOWNLOAD_URL}/{quote(identifier, safe='')}/{quote(file_name)}"
        if link not in links:
            links.append(link)
    return tuple(links)


def parse_archive_item(
    item: dict[str, JsonValue], download_links: tuple[str, ...], query_language: LanguageCode
) -> DiscoveredCandidate | None:
    identifier = string_value(item.get("identifier"))
    title = clean_plain_text(string_value(item.get("title")))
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
        authors=tuple(clean_plain_text(name) for name in string_list(item.get("creator"))),
        publication_year=extract_year(item.get("date")),
        doi=None,
        isbn=None,
        arxiv_id=None,
        landing_url=f"{ARCHIVE_DETAILS_URL}/{quote(identifier, safe='')}",
        open_download_urls=download_links,
        abstract_or_snippet=clean_plain_text(descriptions[0]) if descriptions else "",
        license_label=string_value(item.get("licenseurl")),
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
        results: list[DiscoveredCandidate] = []
        limit = query.max_candidates_per_provider_language
        for lang_group in query.language_queries:
            buckets = [
                self._search_term(term, lang_group.language, limit, http)
                for term in lang_group.book_queries
                if term.strip()
            ]
            results.extend(collect_round_robin(buckets, limit))
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            {"provider": ARCHIVE_PROVIDER_NAME, "candidate_count": len(results)},
        )
        return tuple(results)

    def _search_term(
        self, term: str, language: LanguageCode, limit: int, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        url, params = archive_search_request(term, language, limit)
        payload = require_json_object(http.get_json(url, params), ARCHIVE_PROVIDER_NAME)
        items = require_json_list(payload.get("items"), ARCHIVE_PROVIDER_NAME, "items")
        found: list[DiscoveredCandidate] = []
        for raw_item in items[:limit]:
            item = mapping_value(raw_item)
            identifier = string_value(item.get("identifier")) if item is not None else None
            if item is None or identifier is None:
                continue
            metadata = require_json_object(
                http.get_json(archive_metadata_url(identifier), {}), ARCHIVE_PROVIDER_NAME
            )
            candidate = parse_archive_item(
                item, archive_download_links(identifier, metadata), language
            )
            if candidate is not None:
                found.append(candidate)
        return tuple(found)
