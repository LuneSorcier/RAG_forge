from typing import override

from m02_runtime.api import RunLogger
from m02_runtime.contracts import JsonValue, LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
    ProviderNotConfigured,
)
from m07_scholarly.languages import resolve_language
from m07_scholarly.parsing import (
    clean_plain_text,
    collect_round_robin,
    dedupe_http_urls,
    extract_year,
    list_value,
    mapping_value,
    normalize_arxiv_id,
    normalize_doi,
    require_json_list,
    require_json_object,
    string_value,
)
from m07_scholarly.providers_openalex import MODULE_ID

CORE_WORKS_URL: str = "https://api.core.ac.uk/v3/search/works"
CORE_PROVIDER_NAME: str = "core"
CORE_PRIORITY_RANK: int = 6


def _core_authors(work: dict[str, JsonValue]) -> tuple[str, ...]:
    names: list[str] = []
    for entry in list_value(work.get("authors")):
        if isinstance(entry, str) and entry.strip():
            names.append(clean_plain_text(entry))
            continue
        author = mapping_value(entry)
        name = string_value(author.get("name")) if author is not None else None
        if name is not None:
            names.append(clean_plain_text(name))
    return tuple(names)


def _core_language_raw(work: dict[str, JsonValue]) -> str | None:
    raw = work.get("language")
    if isinstance(raw, str):
        return raw
    block = mapping_value(raw)
    if block is None:
        return None
    for key in ("code", "id", "name"):
        found = string_value(block.get(key))
        if found is not None:
            return found
    return None


def _core_urls(work: dict[str, JsonValue], doi: str | None) -> tuple[str | None, tuple[str, ...]]:
    display_links: list[str | None] = []
    download_links: list[str | None] = [string_value(work.get("downloadUrl"))]
    for entry in list_value(work.get("links")):
        link = mapping_value(entry)
        if link is None:
            continue
        link_type = (string_value(link.get("type")) or "").lower()
        url = string_value(link.get("url"))
        if link_type == "display":
            display_links.append(url)
        elif link_type == "download":
            download_links.append(url)
    download_links.extend(
        string_value(url_item) for url_item in list_value(work.get("sourceFulltextUrls"))
    )
    work_id = work.get("id")
    work_id_str = (
        str(work_id) if isinstance(work_id, (int, str)) and not isinstance(work_id, bool) else None
    )
    display_links.extend(
        (
            f"https://core.ac.uk/works/{work_id_str}" if work_id_str else None,
            f"https://doi.org/{doi}" if doi else None,
            *download_links,
        )
    )
    landings = dedupe_http_urls(display_links)
    return (landings[0] if landings else None, dedupe_http_urls(download_links))


def _parse_core_work(
    raw_work: JsonValue, query_language: LanguageCode
) -> DiscoveredCandidate | None:
    work = mapping_value(raw_work)
    if work is None:
        return None
    title = clean_plain_text(string_value(work.get("title")))
    doi = normalize_doi(string_value(work.get("doi")))
    landing_url, open_urls = _core_urls(work, doi)
    if not title or landing_url is None:
        return None
    year = extract_year(work.get("yearPublished")) or extract_year(work.get("publishedDate"))
    language, language_from_record = resolve_language(_core_language_raw(work), query_language)
    return DiscoveredCandidate(
        provider_name=CORE_PROVIDER_NAME,
        provider_priority_rank=CORE_PRIORITY_RANK,
        source_kind="academic_paper",
        title=title,
        authors=_core_authors(work),
        publication_year=year,
        doi=doi,
        isbn=None,
        arxiv_id=normalize_arxiv_id(string_value(work.get("arxivId"))),
        landing_url=landing_url,
        open_download_urls=open_urls,
        abstract_or_snippet=clean_plain_text(string_value(work.get("abstract"))),
        license_label=string_value(work.get("license")),
        language=language,
        language_from_record=language_from_record,
    )


class CoreProvider(HarvestProvider):
    def __init__(self, api_key: str | None, logger: RunLogger) -> None:
        self._api_key = api_key.strip() if api_key else None
        self._logger = logger

    @property
    @override
    def name(self) -> str:
        return CORE_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper",)

    @property
    @override
    def priority_rank(self) -> int:
        return CORE_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        if not self._api_key:
            self._logger.event(
                MODULE_ID,
                "INFO",
                "provider_skipped_unconfigured",
                {"provider": CORE_PROVIDER_NAME, "reason": "missing_api_key"},
            )
            message = "CORE API key is not configured"
            raise ProviderNotConfigured(message)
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
            {"provider": CORE_PROVIDER_NAME, "candidate_count": len(results)},
        )
        return tuple(results)

    def _search_term(
        self,
        term: str,
        language: LanguageCode,
        limit: int,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        params = {"q": term.strip(), "limit": str(limit)}
        headers = {"Authorization": f"Bearer {self._api_key}"}
        payload = require_json_object(
            http.get_json(CORE_WORKS_URL, params, headers=headers),
            CORE_PROVIDER_NAME,
        )
        if "results" not in payload and payload.get("totalHits") == 0:
            return ()
        items = require_json_list(payload.get("results"), CORE_PROVIDER_NAME, "results")
        parsed = [_parse_core_work(item, language) for item in items]
        return tuple(item for item in parsed if item is not None)
