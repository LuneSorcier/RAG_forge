from typing import override

from m02_runtime.api import RunLogger
from m02_runtime.contracts import JsonValue, LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
)
from m07_scholarly.languages import resolve_language
from m07_scholarly.parsing import (
    clean_plain_text,
    collect_round_robin,
    dedupe_http_urls,
    extract_year,
    list_value,
    mapping_value,
    normalize_doi,
    normalize_isbn,
    preferred_isbn,
    require_json_list,
    require_json_object,
    search_log_payload,
    string_value,
)
from m07_scholarly.providers_openalex import MODULE_ID

CROSSREF_WORKS_URL: str = "https://api.crossref.org/works"
CROSSREF_PROVIDER_NAME: str = "crossref"
CROSSREF_PRIORITY_RANK: int = 2
CROSSREF_DATE_KEYS: tuple[str, ...] = ("issued", "published-print", "published-online", "created")
CROSSREF_BOOK_TYPES: frozenset[str] = frozenset(
    {"book", "monograph", "edited-book", "reference-book", "book-chapter"}
)


def _crossref_title(item: dict[str, JsonValue]) -> str:
    for entry in list_value(item.get("title")):
        text = string_value(entry)
        if text is not None:
            return clean_plain_text(text)
    return ""


def _crossref_authors(item: dict[str, JsonValue]) -> tuple[str, ...]:
    names: list[str] = []
    for entry in list_value(item.get("author")):
        author = mapping_value(entry)
        if author is None:
            continue
        given = string_value(author.get("given"))
        family = string_value(author.get("family"))
        org_name = string_value(author.get("name"))
        combined = " ".join(part for part in (given, family) if part)
        chosen = combined if combined else org_name
        if chosen:
            names.append(chosen)
    return tuple(names)


def _crossref_year(item: dict[str, JsonValue]) -> int | None:
    for key in CROSSREF_DATE_KEYS:
        block = mapping_value(item.get(key))
        date_parts = list_value(block.get("date-parts")) if block is not None else []
        first_row = list_value(date_parts[0]) if date_parts else []
        if first_row:
            year = extract_year(first_row[0])
            if year is not None:
                return year
    return None


def _crossref_download_urls(item: dict[str, JsonValue]) -> tuple[str, ...]:
    pdf_urls: list[str | None] = []
    other_urls: list[str | None] = []
    for entry in list_value(item.get("link")):
        link = mapping_value(entry)
        if link is None:
            continue
        url = string_value(link.get("URL"))
        content_type = (string_value(link.get("content-type")) or "").lower()
        if "pdf" in content_type or (url is not None and url.lower().endswith(".pdf")):
            pdf_urls.append(url)
        elif content_type == "unspecified":
            other_urls.append(url)
    return dedupe_http_urls([*pdf_urls, *other_urls])


def _crossref_license(item: dict[str, JsonValue]) -> str | None:
    for entry in list_value(item.get("license")):
        record = mapping_value(entry)
        url = string_value(record.get("URL")) if record is not None else None
        if url is not None:
            return url
    return None


def _crossref_isbn(item: dict[str, JsonValue]) -> str | None:
    raw = item.get("ISBN")
    if isinstance(raw, str):
        return normalize_isbn(raw)
    entries = [text for entry in list_value(raw) if (text := string_value(entry)) is not None]
    return preferred_isbn(entries)


def _crossref_source_kind(item: dict[str, JsonValue]) -> SourceKind:
    work_type = (string_value(item.get("type")) or "").lower()
    return "book" if work_type in CROSSREF_BOOK_TYPES else "academic_paper"


def _parse_crossref_item(
    raw_item: JsonValue, query_language: LanguageCode
) -> DiscoveredCandidate | None:
    item = mapping_value(raw_item)
    if item is None:
        return None
    title = _crossref_title(item)
    doi = normalize_doi(string_value(item.get("DOI")))
    urls = dedupe_http_urls(
        (string_value(item.get("URL")), f"https://doi.org/{doi}" if doi else None)
    )
    if not title or not urls:
        return None
    language, language_from_record = resolve_language(
        string_value(item.get("language")), query_language
    )
    return DiscoveredCandidate(
        provider_name=CROSSREF_PROVIDER_NAME,
        provider_priority_rank=CROSSREF_PRIORITY_RANK,
        source_kind=_crossref_source_kind(item),
        title=title,
        authors=_crossref_authors(item),
        publication_year=_crossref_year(item),
        doi=doi,
        isbn=_crossref_isbn(item),
        arxiv_id=None,
        landing_url=urls[0],
        open_download_urls=_crossref_download_urls(item),
        abstract_or_snippet=clean_plain_text(string_value(item.get("abstract"))),
        license_label=_crossref_license(item),
        language=language,
        language_from_record=language_from_record,
    )


class CrossrefProvider(HarvestProvider):
    def __init__(self, contact_email: str, logger: RunLogger) -> None:
        self._contact_email = contact_email.strip()
        self._logger = logger

    @property
    @override
    def name(self) -> str:
        return CROSSREF_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper", "book")

    @property
    @override
    def priority_rank(self) -> int:
        return CROSSREF_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        results: list[DiscoveredCandidate] = []
        for lang_group in query.language_queries:
            buckets = [
                self._search_term(
                    term, lang_group.language, query.max_candidates_per_provider_language, http
                )
                for term in lang_group.academic_queries
                if term.strip()
            ]
            results.extend(collect_round_robin(buckets, query.max_candidates_per_provider_language))
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            search_log_payload(CROSSREF_PROVIDER_NAME, results),
        )
        return tuple(results)

    def _search_term(
        self,
        term: str,
        language: LanguageCode,
        limit: int,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        params = {"query": term.strip(), "rows": str(limit)}
        secret_params = {"mailto": self._contact_email} if self._contact_email else None
        payload = require_json_object(
            http.get_json(CROSSREF_WORKS_URL, params, secret_params=secret_params),
            CROSSREF_PROVIDER_NAME,
        )
        message = require_json_object(payload.get("message"), CROSSREF_PROVIDER_NAME)
        items = require_json_list(message.get("items"), CROSSREF_PROVIDER_NAME, "items")
        parsed = [_parse_crossref_item(item, language) for item in items]
        return tuple(item for item in parsed if item is not None)
