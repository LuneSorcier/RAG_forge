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
from m07_scholarly.languages import resolve_language
from m07_scholarly.parsing import (
    clean_plain_text,
    collect_round_robin,
    dedupe_http_urls,
    extract_year,
    list_value,
    mapping_value,
    normalize_doi,
    require_json_list,
    require_json_object,
    string_value,
)
from m07_scholarly.providers_openalex import MODULE_ID

DOAJ_ARTICLES_URL: str = "https://doaj.org/api/search/articles"
DOAJ_PROVIDER_NAME: str = "doaj"
DOAJ_PRIORITY_RANK: int = 7


def _doaj_authors(bibjson: dict[str, JsonValue]) -> tuple[str, ...]:
    names: list[str] = []
    for entry in list_value(bibjson.get("author")):
        author = mapping_value(entry)
        name = string_value(author.get("name")) if author is not None else None
        if name is not None:
            names.append(clean_plain_text(name))
    return tuple(names)


def _doaj_doi(bibjson: dict[str, JsonValue]) -> str | None:
    for entry in list_value(bibjson.get("identifier")):
        ident = mapping_value(entry)
        if ident is None:
            continue
        id_type = (string_value(ident.get("type")) or "").lower()
        if id_type == "doi":
            doi = normalize_doi(string_value(ident.get("id")))
            if doi is not None:
                return doi
    return None


def _doaj_links(
    bibjson: dict[str, JsonValue], record_id: str | None, doi: str | None
) -> tuple[str | None, tuple[str, ...]]:
    pdf_urls: list[str | None] = []
    other_fulltext: list[str | None] = []
    for entry in list_value(bibjson.get("link")):
        link = mapping_value(entry)
        if link is None:
            continue
        url = string_value(link.get("url"))
        content_type = (string_value(link.get("content_type")) or "").lower()
        if "pdf" in content_type or (url is not None and url.lower().endswith(".pdf")):
            pdf_urls.append(url)
        else:
            other_fulltext.append(url)
    open_urls = dedupe_http_urls([*pdf_urls, *other_fulltext])
    landings = dedupe_http_urls(
        (
            *other_fulltext,
            *pdf_urls,
            f"https://doi.org/{doi}" if doi else None,
            f"https://doaj.org/article/{record_id}" if record_id else None,
        )
    )
    return (landings[0] if landings else None, open_urls)


def _doaj_license(bibjson: dict[str, JsonValue]) -> str | None:
    for entry in list_value(bibjson.get("license")):
        lic = mapping_value(entry)
        if lic is None:
            continue
        lic_type = string_value(lic.get("type"))
        version = string_value(lic.get("version"))
        if lic_type and version:
            return f"{lic_type} {version}"
        chosen = lic_type or string_value(lic.get("url"))
        if chosen is not None:
            return chosen
    return None


def _doaj_language(bibjson: dict[str, JsonValue]) -> str | None:
    for entry in list_value(bibjson.get("language")):
        found = string_value(entry)
        if found is not None:
            return found
    journal = mapping_value(bibjson.get("journal"))
    if journal is None:
        return None
    for entry in list_value(journal.get("language")):
        found = string_value(entry)
        if found is not None:
            return found
    return None


def _parse_doaj_article(
    raw_item: JsonValue, query_language: LanguageCode
) -> DiscoveredCandidate | None:
    record = mapping_value(raw_item)
    bibjson = mapping_value(record.get("bibjson")) if record is not None else None
    if record is None or bibjson is None:
        return None
    title = clean_plain_text(string_value(bibjson.get("title")))
    doi = _doaj_doi(bibjson)
    landing_url, open_urls = _doaj_links(bibjson, string_value(record.get("id")), doi)
    if not title or landing_url is None:
        return None
    language, language_from_record = resolve_language(_doaj_language(bibjson), query_language)
    return DiscoveredCandidate(
        provider_name=DOAJ_PROVIDER_NAME,
        provider_priority_rank=DOAJ_PRIORITY_RANK,
        source_kind="academic_paper",
        title=title,
        authors=_doaj_authors(bibjson),
        publication_year=extract_year(bibjson.get("year")),
        doi=doi,
        isbn=None,
        arxiv_id=None,
        landing_url=landing_url,
        open_download_urls=open_urls,
        abstract_or_snippet=clean_plain_text(string_value(bibjson.get("abstract"))),
        license_label=_doaj_license(bibjson),
        language=language,
        language_from_record=language_from_record,
    )


class DoajProvider(HarvestProvider):
    def __init__(self, logger: RunLogger) -> None:
        self._logger = logger

    @property
    @override
    def name(self) -> str:
        return DOAJ_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper",)

    @property
    @override
    def priority_rank(self) -> int:
        return DOAJ_PRIORITY_RANK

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
            {"provider": DOAJ_PROVIDER_NAME, "candidate_count": len(results)},
        )
        return tuple(results)

    def _search_term(
        self,
        term: str,
        language: LanguageCode,
        limit: int,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        encoded_term = quote(term.strip(), safe="")
        url = f"{DOAJ_ARTICLES_URL}/{encoded_term}"
        params = {"page": "1", "pageSize": str(limit)}
        payload = require_json_object(http.get_json(url, params), DOAJ_PROVIDER_NAME)
        items = require_json_list(payload.get("results"), DOAJ_PROVIDER_NAME, "results")
        parsed = [_parse_doaj_article(item, language) for item in items]
        return tuple(item for item in parsed if item is not None)
