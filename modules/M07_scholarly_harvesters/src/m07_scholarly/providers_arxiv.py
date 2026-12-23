from typing import override

from m02_runtime.api import RunLogger
from m02_runtime.contracts import LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
)
from m07_scholarly.arxiv_query import arxiv_search_query
from m07_scholarly.parsing import (
    clean_plain_text,
    collect_round_robin,
    dedupe_http_urls,
    extract_year,
    normalize_arxiv_id,
    normalize_doi,
)
from m07_scholarly.providers_openalex import MODULE_ID
from m07_scholarly.xml_safe import XmlNode, parse_xml

ARXIV_API_URL: str = "https://export.arxiv.org/api/query"
ARXIV_PROVIDER_NAME: str = "arxiv"
ARXIV_PRIORITY_RANK: int = 5
ARXIV_SUPPORTED_LANGUAGES: frozenset[LanguageCode] = frozenset({"en"})


def _arxiv_authors(entry: XmlNode) -> tuple[str, ...]:
    names: list[str] = []
    for author in entry.find_children("author"):
        name_node = author.find_child("name")
        if name_node is not None:
            cleaned = clean_plain_text(name_node.direct_text())
            if cleaned:
                names.append(cleaned)
    return tuple(names)


def _arxiv_links(
    entry: XmlNode, id_url: str | None, arxiv_id: str | None
) -> tuple[str | None, tuple[str, ...]]:
    landing_candidates: list[str | None] = []
    pdf_candidates: list[str | None] = []
    for link in entry.find_children("link"):
        href = link.attrib.get("href")
        title_attr = link.attrib.get("title", "").lower()
        type_attr = link.attrib.get("type", "").lower()
        rel_attr = link.attrib.get("rel", "").lower()
        if title_attr == "pdf" or "pdf" in type_attr:
            pdf_candidates.append(href)
        elif rel_attr == "alternate":
            landing_candidates.append(href)
    landing_candidates.append(id_url)
    if arxiv_id is not None:
        pdf_candidates.append(f"https://arxiv.org/pdf/{arxiv_id}")
    landings = dedupe_http_urls(landing_candidates)
    return (landings[0] if landings else None, dedupe_http_urls(pdf_candidates))


def _parse_arxiv_entry(entry: XmlNode, query_language: LanguageCode) -> DiscoveredCandidate | None:
    title_node = entry.find_child("title")
    title = clean_plain_text(title_node.all_text()) if title_node is not None else ""
    id_node = entry.find_child("id")
    id_url = id_node.direct_text() if id_node is not None else None
    arxiv_id = normalize_arxiv_id(id_url)
    landing_url, open_urls = _arxiv_links(entry, id_url, arxiv_id)
    if not title or landing_url is None:
        return None
    published_node = entry.find_child("published") or entry.find_child("updated")
    year = extract_year(published_node.direct_text()) if published_node is not None else None
    doi_node = entry.find_child("doi")
    doi = normalize_doi(doi_node.direct_text()) if doi_node is not None else None
    summary_node = entry.find_child("summary")
    summary = clean_plain_text(summary_node.all_text()) if summary_node is not None else ""
    return DiscoveredCandidate(
        provider_name=ARXIV_PROVIDER_NAME,
        provider_priority_rank=ARXIV_PRIORITY_RANK,
        source_kind="academic_paper",
        title=title,
        authors=_arxiv_authors(entry),
        publication_year=year,
        doi=doi,
        isbn=None,
        arxiv_id=arxiv_id,
        landing_url=landing_url,
        open_download_urls=open_urls,
        abstract_or_snippet=summary,
        license_label=None,
        language=query_language,
        language_from_record=False,
    )


class ArxivProvider(HarvestProvider):
    def __init__(self, logger: RunLogger) -> None:
        self._logger = logger

    @property
    @override
    def name(self) -> str:
        return ARXIV_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper",)

    @property
    @override
    def priority_rank(self) -> int:
        return ARXIV_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return ARXIV_SUPPORTED_LANGUAGES

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        results: list[DiscoveredCandidate] = []
        for lang_group in query.language_queries:
            if lang_group.language not in ARXIV_SUPPORTED_LANGUAGES:
                continue
            buckets = [
                self._search_term(
                    term, lang_group.language, query.max_candidates_per_provider_language, http
                )
                for term in lang_group.academic_queries
                if arxiv_search_query(term)
            ]
            results.extend(collect_round_robin(buckets, query.max_candidates_per_provider_language))
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            {"provider": ARXIV_PROVIDER_NAME, "candidate_count": len(results)},
        )
        return tuple(results)

    def _search_term(
        self,
        term: str,
        language: LanguageCode,
        limit: int,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        params = {
            "search_query": arxiv_search_query(term),
            "start": "0",
            "max_results": str(limit),
        }
        xml_text = http.get_text(ARXIV_API_URL, params)
        root = parse_xml(xml_text, ARXIV_PROVIDER_NAME)
        parsed = [_parse_arxiv_entry(entry, language) for entry in root.find_children("entry")]
        return tuple(item for item in parsed if item is not None)
