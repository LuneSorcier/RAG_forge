from typing import override

from m02_runtime.api import RunLogger
from m02_runtime.contracts import JsonValue, LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
)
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

S2_SEARCH_URL: str = "https://api.semanticscholar.org/graph/v1/paper/search"
S2_PROVIDER_NAME: str = "semantic_scholar"
S2_PRIORITY_RANK: int = 3
S2_FIELDS: str = "title,authors,year,externalIds,url,openAccessPdf,abstract"


def _s2_authors(paper: dict[str, JsonValue]) -> tuple[str, ...]:
    names: list[str] = []
    for entry in list_value(paper.get("authors")):
        author = mapping_value(entry)
        name = string_value(author.get("name")) if author is not None else None
        if name is not None:
            names.append(name)
    return tuple(names)


def _s2_landing_url(
    paper: dict[str, JsonValue], doi: str | None, arxiv_id: str | None
) -> str | None:
    paper_id = string_value(paper.get("paperId"))
    candidates = (
        string_value(paper.get("url")),
        f"https://www.semanticscholar.org/paper/{paper_id}" if paper_id else None,
        f"https://doi.org/{doi}" if doi else None,
        f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else None,
    )
    urls = dedupe_http_urls(candidates)
    return urls[0] if urls else None


def _parse_s2_paper(
    raw_paper: JsonValue, query_language: LanguageCode
) -> DiscoveredCandidate | None:
    paper = mapping_value(raw_paper)
    if paper is None:
        return None
    title = clean_plain_text(string_value(paper.get("title")))
    ext_ids = mapping_value(paper.get("externalIds"))
    doi = normalize_doi(string_value(ext_ids.get("DOI"))) if ext_ids is not None else None
    arxiv_id = (
        normalize_arxiv_id(string_value(ext_ids.get("ArXiv"))) if ext_ids is not None else None
    )
    landing_url = _s2_landing_url(paper, doi, arxiv_id)
    if not title or landing_url is None:
        return None
    oa_pdf = mapping_value(paper.get("openAccessPdf"))
    open_urls = dedupe_http_urls((string_value(oa_pdf.get("url")) if oa_pdf is not None else None,))
    license_label = string_value(oa_pdf.get("license")) if oa_pdf is not None else None
    return DiscoveredCandidate(
        provider_name=S2_PROVIDER_NAME,
        provider_priority_rank=S2_PRIORITY_RANK,
        source_kind="academic_paper",
        title=title,
        authors=_s2_authors(paper),
        publication_year=extract_year(paper.get("year")),
        doi=doi,
        isbn=None,
        arxiv_id=arxiv_id,
        landing_url=landing_url,
        open_download_urls=open_urls,
        abstract_or_snippet=clean_plain_text(string_value(paper.get("abstract"))),
        license_label=license_label,
        language=query_language,
        language_from_record=False,
    )


class SemanticScholarProvider(HarvestProvider):
    def __init__(self, api_key: str | None, logger: RunLogger) -> None:
        self._api_key = api_key.strip() if api_key else None
        self._logger = logger

    @property
    @override
    def name(self) -> str:
        return S2_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper",)

    @property
    @override
    def priority_rank(self) -> int:
        return S2_PRIORITY_RANK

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
            {"provider": S2_PROVIDER_NAME, "candidate_count": len(results)},
        )
        return tuple(results)

    def _search_term(
        self,
        term: str,
        language: LanguageCode,
        limit: int,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        params = {"query": term.strip(), "limit": str(limit), "fields": S2_FIELDS}
        headers = {"x-api-key": self._api_key} if self._api_key else None
        payload = require_json_object(
            http.get_json(S2_SEARCH_URL, params, headers=headers),
            S2_PROVIDER_NAME,
        )
        if "data" not in payload and payload.get("total") == 0:
            return ()
        items = require_json_list(payload.get("data"), S2_PROVIDER_NAME, "data")
        parsed = [_parse_s2_paper(item, language) for item in items]
        return tuple(item for item in parsed if item is not None)
