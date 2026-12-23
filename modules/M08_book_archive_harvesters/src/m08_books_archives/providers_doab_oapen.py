from types import MappingProxyType
from typing import override
from urllib.parse import urljoin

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
    first_year,
    mapping_value,
    normalize_search_term,
    preferred_isbn,
    query_normalization_log_payload,
    require_json_list,
    search_log_payload,
    string_value,
)
from m08_books_archives.providers_open_library import MODULE_ID
from m08_books_archives.term_isolation import (
    CANONICAL_LANGUAGE_LABEL,
    TermIsolation,
    book_language_terms,
)
from m08_books_archives.urls import dedupe_http_urls, normalize_doi

DOAB_OAPEN_BASE_URL: str = "https://library.oapen.org"
DOAB_OAPEN_SEARCH_URL: str = "https://library.oapen.org/rest/search"
DOAB_OAPEN_PROVIDER_NAME: str = "doab_oapen"
DOAB_OAPEN_PRIORITY_RANK: int = 11
DOAB_OAPEN_EXPAND: str = "metadata,bitstreams"
DOAB_OAPEN_HEADERS: MappingProxyType[str, str] = MappingProxyType({"Accept": "application/json"})
PROTECTED_WORDS: frozenset[str] = frozenset({"encrypted", "lcp", "acs", "drm"})
PDF_RANK: int = 0
EPUB_RANK: int = 1
AUTHOR_META_KEYS: tuple[str, ...] = (
    "dc.contributor.author",
    "dc.creator",
    "dc.contributor.editor",
    "dc.contributor",
)
DOI_META_KEYS: tuple[str, ...] = (
    "oapen.identifier.doi",
    "dc.identifier.doi",
    "dc.identifier",
    "dc.identifier.uri",
)
ISBN_META_KEYS: tuple[str, ...] = ("dc.identifier.isbn", "oapen.identifier.isbn", "dc.identifier")
DATE_META_KEYS: tuple[str, ...] = ("dc.date.issued", "dc.date.available", "dc.date")
LICENSE_META_KEYS: tuple[str, ...] = ("dc.rights.uri", "dc.rights", "oapen.relation.license")


def doab_oapen_request(term: str, limit: int) -> tuple[str, dict[str, str]]:
    cleaned = normalize_search_term(term)
    params = {"query": cleaned, "expand": DOAB_OAPEN_EXPAND, "limit": str(limit)}
    return (DOAB_OAPEN_SEARCH_URL, params)


def _metadata_index(item: dict[str, JsonValue]) -> dict[str, tuple[str, ...]]:
    raw_metadata = item.get("metadata")
    if not isinstance(raw_metadata, list):
        return {}
    grouped: dict[str, list[str]] = {}
    for entry in raw_metadata:
        record = mapping_value(entry)
        if record is None:
            continue
        key = string_value(record.get("key"))
        value = string_value(record.get("value"))
        if key is not None and value is not None:
            grouped.setdefault(key.lower(), []).append(value)
    return {key: tuple(values) for key, values in grouped.items()}


def _first_meta(meta: dict[str, tuple[str, ...]], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        values = meta.get(key)
        if values:
            return values[0]
    return None


def _collect_meta(meta: dict[str, tuple[str, ...]], keys: tuple[str, ...]) -> tuple[str, ...]:
    collected: list[str] = []
    for key in keys:
        collected.extend(meta.get(key, ()))
    return tuple(collected)


def _oapen_title(item: dict[str, JsonValue], meta: dict[str, tuple[str, ...]]) -> str:
    raw_title = _first_meta(meta, ("dc.title",)) or string_value(item.get("name"))
    title = clean_plain_text(raw_title)
    subtitle = clean_plain_text(_first_meta(meta, ("dc.title.subtitle",)))
    return f"{title}: {subtitle}" if title and subtitle else title


def _oapen_authors(meta: dict[str, tuple[str, ...]]) -> tuple[str, ...]:
    for key in AUTHOR_META_KEYS:
        values = meta.get(key)
        if values:
            cleaned = (clean_plain_text(name) for name in values)
            return tuple(name for name in cleaned if name)
    return ()


def _oapen_doi(meta: dict[str, tuple[str, ...]]) -> str | None:
    for value in _collect_meta(meta, DOI_META_KEYS):
        normalized = normalize_doi(value)
        if normalized is not None:
            return normalized
    return None


def _oapen_landing_url(
    item: dict[str, JsonValue], meta: dict[str, tuple[str, ...]], doi: str | None
) -> str | None:
    handle = string_value(item.get("handle"))
    handle_url = f"{DOAB_OAPEN_BASE_URL}/handle/{handle.lstrip('/')}" if handle else None
    doi_url = f"https://doi.org/{doi}" if doi is not None else None
    candidates = (
        *meta.get("dc.identifier.uri", ()),
        handle_url,
        *meta.get("oapen.relation.isavailableat", ()),
        doi_url,
    )
    urls = dedupe_http_urls(candidates)
    return urls[0] if urls else None


def _bitstream_format_rank(record: dict[str, JsonValue]) -> int | None:
    bundle = string_value(record.get("bundleName"))
    mime = (string_value(record.get("mimeType")) or "").lower()
    fmt = (string_value(record.get("format")) or "").lower()
    name = (string_value(record.get("name")) or "").lower()
    combined_words = frozenset(f"{mime} {fmt} {name}".replace("/", " ").split())
    if (bundle is not None and bundle.upper() != "ORIGINAL") or (PROTECTED_WORDS & combined_words):
        return None
    if "pdf" in mime or "pdf" in fmt or name.endswith(".pdf"):
        return PDF_RANK
    if "epub" in mime or "epub" in fmt or name.endswith(".epub"):
        return EPUB_RANK
    return None


def _bitstream_url(record: dict[str, JsonValue]) -> str | None:
    raw_link = (
        string_value(record.get("retrieveLink"))
        or string_value(record.get("url"))
        or string_value(record.get("link"))
    )
    if raw_link is None:
        return None
    resolved = urljoin(f"{DOAB_OAPEN_BASE_URL}/", raw_link)
    urls = dedupe_http_urls((resolved,))
    return urls[0] if urls else None


def _oapen_bitstream_links(item: dict[str, JsonValue]) -> tuple[str, ...]:
    raw_bitstreams = item.get("bitstreams")
    if not isinstance(raw_bitstreams, list):
        return ()
    ranked: dict[str, int] = {}
    for entry in raw_bitstreams:
        record = mapping_value(entry)
        if record is None:
            continue
        rank = _bitstream_format_rank(record)
        link = _bitstream_url(record) if rank is not None else None
        if rank is None or link is None:
            continue
        if link not in ranked or rank < ranked[link]:
            ranked[link] = rank
    return tuple(sorted(ranked, key=ranked.__getitem__))


def _extract_oapen_items(payload: JsonValue) -> list[JsonValue]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for field in ("results", "items"):
            if field in payload:
                return require_json_list(payload[field], DOAB_OAPEN_PROVIDER_NAME, field)
    message = f"{DOAB_OAPEN_PROVIDER_NAME} returned an invalid JSON payload"
    raise ProviderResponseInvalid(message)


def parse_doab_oapen_item(
    raw_item: JsonValue, query_language: LanguageCode | None
) -> DiscoveredCandidate | None:
    item = mapping_value(raw_item)
    if item is None:
        return None
    meta = _metadata_index(item)
    title = _oapen_title(item, meta)
    doi = _oapen_doi(meta)
    landing_url = _oapen_landing_url(item, meta, doi)
    if not title or landing_url is None:
        return None
    raw_languages = _collect_meta(meta, ("dc.language", "dc.language.iso"))
    language, from_record = resolve_record_languages(raw_languages, query_language)
    abstract = clean_plain_text(_first_meta(meta, ("dc.description.abstract", "dc.description")))
    return DiscoveredCandidate(
        provider_name=DOAB_OAPEN_PROVIDER_NAME,
        provider_priority_rank=DOAB_OAPEN_PRIORITY_RANK,
        source_kind="book",
        title=title,
        authors=_oapen_authors(meta),
        publication_year=first_year(list(_collect_meta(meta, DATE_META_KEYS))),
        doi=doi,
        isbn=preferred_isbn(_collect_meta(meta, ISBN_META_KEYS)),
        arxiv_id=None,
        landing_url=landing_url,
        open_download_urls=_oapen_bitstream_links(item),
        abstract_or_snippet=abstract,
        license_label=_first_meta(meta, LICENSE_META_KEYS),
        language=language,
        language_from_record=from_record,
    )


class DoabOapenProvider(HarvestProvider):
    def __init__(self, logger: RunLogger) -> None:
        self._logger = logger

    @property
    @override
    def name(self) -> str:
        return DOAB_OAPEN_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("book",)

    @property
    @override
    def priority_rank(self) -> int:
        return DOAB_OAPEN_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        limit = query.max_candidates_per_provider_language
        results = TermIsolation(MODULE_ID, DOAB_OAPEN_PROVIDER_NAME, self._logger).harvest(
            book_language_terms(query),
            limit,
            lambda term, language: self._search_term(term, language, limit, http),
        )
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            search_log_payload(DOAB_OAPEN_PROVIDER_NAME, results),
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
                    DOAB_OAPEN_PROVIDER_NAME,
                    language or CANONICAL_LANGUAGE_LABEL,
                    len(raw_collapsed),
                    len(normalized),
                ),
            )
        url, params = doab_oapen_request(normalized, limit)
        payload = http.get_json(url, params, headers=DOAB_OAPEN_HEADERS)
        items = _extract_oapen_items(payload)
        parsed = [parse_doab_oapen_item(item, language) for item in items]
        return tuple(item for item in parsed if item is not None)[:limit]
