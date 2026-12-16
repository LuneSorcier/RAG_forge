from typing import override

from m02_runtime.api import RunLogger
from m02_runtime.contracts import LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
)
from m07_scholarly.languages import PUBMED_LANGUAGE_NAMES, resolve_language
from m07_scholarly.parsing import (
    clean_plain_text,
    collect_round_robin,
    dedupe_http_urls,
    extract_year,
    normalize_doi,
    normalize_pmc_id,
    require_json_list,
    require_json_object,
    search_log_payload,
    string_value,
)
from m07_scholarly.providers_openalex import MODULE_ID
from m07_scholarly.xml_safe import XmlNode, parse_xml

PUBMED_ESEARCH_URL: str = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
PUBMED_EFETCH_URL: str = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
PUBMED_PROVIDER_NAME: str = "pubmed"
PUBMED_PRIORITY_RANK: int = 4


def _base_queries(query: HarvestQuery) -> tuple[str, ...]:
    for group in query.language_queries:
        cleaned = tuple(term.strip() for term in group.academic_queries if term.strip())
        if group.language == "en" and cleaned:
            return cleaned
    for group in query.language_queries:
        cleaned = tuple(term.strip() for term in group.academic_queries if term.strip())
        if cleaned:
            return cleaned
    return ()


def _pubmed_term(base_query: str, language: LanguageCode) -> str:
    if language == "en":
        return base_query
    language_name = PUBMED_LANGUAGE_NAMES[language]
    return f"({base_query}) AND {language_name}[la]"


def _pubmed_authors(article: XmlNode) -> tuple[str, ...]:
    names: list[str] = []
    for author in article.iter_descendants("Author"):
        collective = author.find_child("CollectiveName")
        if collective is not None and collective.direct_text():
            names.append(clean_plain_text(collective.direct_text()))
            continue
        last_node = author.find_child("LastName")
        fore_node = author.find_child("ForeName") or author.find_child("Initials")
        last_text = last_node.direct_text() if last_node is not None else ""
        fore_text = fore_node.direct_text() if fore_node is not None else ""
        combined = clean_plain_text(f"{fore_text} {last_text}")
        if combined:
            names.append(combined)
    return tuple(names)


def _pubmed_year(article: XmlNode) -> int | None:
    for tag in ("PubDate", "ArticleDate"):
        for node in article.iter_descendants(tag):
            year_node = node.find_child("Year")
            if year_node is not None:
                year = extract_year(year_node.direct_text())
                if year is not None:
                    return year
            medline = node.find_child("MedlineDate")
            if medline is not None:
                year = extract_year(medline.direct_text())
                if year is not None:
                    return year
    return None


def _pubmed_abstract(article: XmlNode) -> str:
    parts: list[str] = []
    for node in article.iter_descendants("AbstractText"):
        body = clean_plain_text(node.all_text())
        if not body:
            continue
        label = node.attrib.get("Label", "").strip()
        if label and label.upper() != "ABSTRACT":
            parts.append(f"{label}: {body}")
        else:
            parts.append(body)
    return " ".join(parts)


def _pubmed_article_id(article_root: XmlNode, id_type: str) -> str | None:
    for node in article_root.iter_descendants("ArticleId"):
        if node.attrib.get("IdType", "").lower() == id_type:
            text = node.direct_text()
            if text:
                return text
    return None


def _pubmed_doi(article_root: XmlNode, article: XmlNode) -> str | None:
    raw = _pubmed_article_id(article_root, "doi")
    if raw is not None:
        return normalize_doi(raw)
    for node in article.iter_descendants("ELocationID"):
        if node.attrib.get("EIdType", "").lower() == "doi":
            doi = normalize_doi(node.direct_text())
            if doi is not None:
                return doi
    return None


def _pubmed_urls(
    pmid: str, doi: str | None, pmc_id: str | None
) -> tuple[str | None, tuple[str, ...]]:
    normalized_pmc = normalize_pmc_id(pmc_id)
    landing_urls = dedupe_http_urls(
        (
            f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else None,
            f"https://doi.org/{doi}" if doi else None,
        )
    )
    open_urls = dedupe_http_urls(
        (
            f"https://pmc.ncbi.nlm.nih.gov/articles/{normalized_pmc}/pdf/"
            if normalized_pmc
            else None,
            f"https://pmc.ncbi.nlm.nih.gov/articles/{normalized_pmc}/" if normalized_pmc else None,
        )
    )
    return (landing_urls[0] if landing_urls else None, open_urls)


def _parse_pubmed_article(
    article_root: XmlNode, query_language: LanguageCode
) -> DiscoveredCandidate | None:
    citation = article_root.find_child("MedlineCitation")
    article = citation.find_child("Article") if citation is not None else None
    if citation is None or article is None:
        return None
    title_node = article.find_child("ArticleTitle")
    title = clean_plain_text(title_node.all_text()) if title_node is not None else ""
    pmid_node = citation.find_child("PMID")
    pmid = pmid_node.direct_text() if pmid_node is not None else ""
    doi = _pubmed_doi(article_root, article)
    landing_url, open_urls = _pubmed_urls(pmid, doi, _pubmed_article_id(article_root, "pmc"))
    if not title or landing_url is None:
        return None
    lang_node = article.find_child("Language")
    language, language_from_record = resolve_language(
        lang_node.direct_text() if lang_node is not None else None, query_language
    )
    return DiscoveredCandidate(
        provider_name=PUBMED_PROVIDER_NAME,
        provider_priority_rank=PUBMED_PRIORITY_RANK,
        source_kind="academic_paper",
        title=title,
        authors=_pubmed_authors(article),
        publication_year=_pubmed_year(article),
        doi=doi,
        isbn=None,
        arxiv_id=None,
        landing_url=landing_url,
        open_download_urls=open_urls,
        abstract_or_snippet=_pubmed_abstract(article),
        license_label=None,
        language=language,
        language_from_record=language_from_record,
    )


class PubMedProvider(HarvestProvider):
    def __init__(self, contact_email: str, logger: RunLogger) -> None:
        self._contact_email = contact_email.strip()
        self._logger = logger

    @property
    @override
    def name(self) -> str:
        return PUBMED_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper",)

    @property
    @override
    def priority_rank(self) -> int:
        return PUBMED_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        terms = _base_queries(query)
        results: list[DiscoveredCandidate] = []
        for lang_group in query.language_queries:
            buckets = [
                self._search_term(
                    _pubmed_term(term, lang_group.language),
                    lang_group.language,
                    query.max_candidates_per_provider_language,
                    http,
                )
                for term in terms
            ]
            results.extend(collect_round_robin(buckets, query.max_candidates_per_provider_language))
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            search_log_payload(PUBMED_PROVIDER_NAME, results),
        )
        return tuple(results)

    def _search_term(
        self,
        term: str,
        language: LanguageCode,
        limit: int,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        secret_params = {"email": self._contact_email} if self._contact_email else None
        esearch_params = {"db": "pubmed", "term": term, "retmax": str(limit), "retmode": "json"}
        payload = require_json_object(
            http.get_json(PUBMED_ESEARCH_URL, esearch_params, secret_params=secret_params),
            PUBMED_PROVIDER_NAME,
        )
        block = require_json_object(payload.get("esearchresult"), PUBMED_PROVIDER_NAME)
        raw_ids = require_json_list(block.get("idlist"), PUBMED_PROVIDER_NAME, "idlist")
        pmids = [text for item in raw_ids if (text := string_value(item)) is not None]
        if not pmids:
            return ()
        efetch_params = {"db": "pubmed", "id": ",".join(pmids), "retmode": "xml"}
        xml_text = http.get_text(PUBMED_EFETCH_URL, efetch_params, secret_params=secret_params)
        root = parse_xml(xml_text, PUBMED_PROVIDER_NAME)
        parsed = [
            _parse_pubmed_article(article, language)
            for article in root.iter_descendants("PubmedArticle")
        ]
        return tuple(item for item in parsed if item is not None)
