import json
from pathlib import Path

import pytest

from m02_runtime.api import open_runtime
from m02_runtime.contracts import JsonValue, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import HarvestProvider, HarvestQuery, LanguageQueries
from m07_scholarly.api import scholarly_providers
from m07_scholarly.parsing import normalize_isbn, normalize_pmc_id, preferred_isbn
from m07_scholarly.selftest.fake_http import FakeHttpClient


def _provider(providers: tuple[HarvestProvider, ...], name: str) -> HarvestProvider:
    for item in providers:
        if item.name == name:
            return item
    pytest.fail(f"Missing provider {name}")


def _query(limit: int = 10) -> HarvestQuery:
    return HarvestQuery(
        topic_slug="marine-biology",
        language_queries=(
            LanguageQueries(
                language="en",
                academic_queries=("sea pineapple",),
                book_queries=(),
                web_queries=(),
            ),
        ),
        max_candidates_per_provider_language=limit,
    )


def _crossref_book_payload(work_type: str) -> JsonValue:
    return {
        "status": "ok",
        "message": {
            "items": [
                {
                    "DOI": "10.1007/978-3-030-81464-9",
                    "URL": "https://doi.org/10.1007/978-3-030-81464-9",
                    "type": work_type,
                    "title": ["Marine Ascidian Handbook"],
                    "ISBN": ["0-13-463837-9", "978-3-030-81464-9"],
                    "issued": {"date-parts": [[2023]]},
                    "language": "en",
                },
                {
                    "DOI": "10.1007/article-1",
                    "URL": "https://doi.org/10.1007/article-1",
                    "type": "journal-article",
                    "title": ["Journal Paper"],
                    "ISBN": ["0-13-463837-9"],
                    "issued": {"date-parts": [[2024]]},
                    "language": "en",
                },
            ]
        },
    }


def _openalex_work(
    work_id: str,
    title: str,
    best_oa: dict[str, JsonValue],
    locations: list[JsonValue] | None = None,
) -> dict[str, JsonValue]:
    work: dict[str, JsonValue] = {
        "id": f"https://openalex.org/{work_id}",
        "doi": f"https://doi.org/10.1000/{work_id.lower()}",
        "display_name": title,
        "best_oa_location": best_oa,
    }
    if locations is not None:
        work["locations"] = locations
    return work


def _openalex_oa_payload() -> JsonValue:
    pmc_url = "https://pmc.ncbi.nlm.nih.gov/articles/PMC1/"
    return {
        "results": [
            _openalex_work(
                "W1",
                "PDF Plus OA Repo",
                {
                    "is_oa": True,
                    "pdf_url": "https://repo.edu/a.pdf",
                    "landing_page_url": "https://doi.org/10.1000/a",
                },
                [
                    {"is_oa": True, "landing_page_url": "https://repo.edu/article/a"},
                    {"is_oa": False, "landing_page_url": "https://paywall.example/a"},
                ],
            ),
            _openalex_work(
                "W2",
                "HTML Only OA",
                {"is_oa": True, "pdf_url": None, "landing_page_url": "https://journal.org/open/b"},
                [
                    {"is_oa": True, "landing_page_url": pmc_url},
                    {"is_oa": False, "landing_page_url": "https://paywall.example/b"},
                ],
            ),
            _openalex_work(
                "W3",
                "DOI Only OA",
                {"is_oa": True, "pdf_url": None, "landing_page_url": "https://doi.org/10.1000/c"},
            ),
        ]
    }


def _s2_derived_payload() -> JsonValue:
    return {
        "total": 3,
        "data": [
            {
                "paperId": "p1",
                "title": "Publisher Plus Preprint",
                "url": "https://www.semanticscholar.org/paper/p1",
                "openAccessPdf": {"url": "https://publisher.org/paper.pdf"},
                "externalIds": {"ArXiv": "2301.00001", "PubMedCentral": "1234567"},
            },
            {
                "paperId": "p2",
                "title": "PMC Only Paper",
                "url": "https://www.semanticscholar.org/paper/p2",
                "openAccessPdf": None,
                "externalIds": {"PubMedCentral": "PMC9876543"},
            },
            {
                "paperId": "p3",
                "title": "Existing ArXiv PDF Paper",
                "url": "https://www.semanticscholar.org/paper/p3",
                "openAccessPdf": {"url": "https://arxiv.org/pdf/2005.11401.pdf"},
                "externalIds": {"ArXiv": "2005.11401"},
            },
        ],
    }


def test_m07_isbn_and_pmc_normalization() -> None:
    assert normalize_isbn("0-13-463837-9") == "0134638379"
    assert normalize_isbn("978-0-13-463837-9") == "9780134638379"
    assert normalize_isbn("12345") is None
    assert preferred_isbn(("0-13-463837-9", "978-0-13-463837-9")) == "9780134638379"
    assert preferred_isbn(("bad", "0-13-463837-x")) == "013463837X"
    assert preferred_isbn(("bad",)) is None
    assert normalize_pmc_id("PMC1234567") == "PMC1234567"
    assert normalize_pmc_id("pmc1234567") == "PMC1234567"
    assert normalize_pmc_id("1234567") == "PMC1234567"
    assert normalize_pmc_id("PMC") is None
    assert normalize_pmc_id("not-a-pmc") is None
    assert normalize_pmc_id("") is None


@pytest.mark.parametrize(
    "work_type",
    ["book", "monograph", "edited-book", "reference-book", "book-chapter"],
)
def test_crossref_extracts_preferred_isbn_and_maps_book_types(
    tmp_path: Path,
    work_type: str,
) -> None:
    payload = _crossref_book_payload(work_type)
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        provider = _provider(scholarly_providers(context), "crossref")
        batch = run_harvest(
            context, _query(), (provider,), FakeHttpClient(json_responder=lambda _c: payload)
        )
        records = [
            json.loads(line)
            for line in context.logger.log_file.read_text(encoding="utf-8").splitlines()
        ]
    assert provider.source_kinds == ("academic_paper", "book")
    assert (batch.candidates[0].source_kind, batch.candidates[0].isbn) == (
        "book",
        "9783030814649",
    )
    assert (batch.candidates[1].source_kind, batch.candidates[1].isbn) == (
        "academic_paper",
        "0134638379",
    )
    completed = [r for r in records if r["event"] == "provider_search_completed"]
    assert completed[-1]["payload"]["with_doi_count"] == 2
    assert completed[-1]["payload"]["with_isbn_count"] == 2
    assert completed[-1]["payload"]["with_open_url_count"] == 0


def test_openalex_appends_oa_landing_urls_and_filters_doi_redirectors(tmp_path: Path) -> None:
    payload = _openalex_oa_payload()
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        provider = _provider(scholarly_providers(context), "openalex")
        batch = run_harvest(
            context, _query(), (provider,), FakeHttpClient(json_responder=lambda _c: payload)
        )
    assert batch.candidates[0].open_download_urls == (
        "https://repo.edu/a.pdf",
        "https://repo.edu/article/a",
    )
    assert batch.candidates[1].open_download_urls == (
        "https://journal.org/open/b",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC1/",
    )
    assert batch.candidates[2].open_download_urls == ("https://doi.org/10.1000/c",)


def test_semantic_scholar_derives_arxiv_and_pmc_pdf_urls(tmp_path: Path) -> None:
    payload = _s2_derived_payload()
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        provider = _provider(scholarly_providers(context), "semantic_scholar")
        batch = run_harvest(
            context, _query(), (provider,), FakeHttpClient(json_responder=lambda _c: payload)
        )
    assert batch.candidates[0].open_download_urls == (
        "https://publisher.org/paper.pdf",
        "https://arxiv.org/pdf/2301.00001",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC1234567/pdf/",
    )
    assert batch.candidates[1].open_download_urls == (
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC9876543/pdf/",
    )
    assert batch.candidates[2].open_download_urls == ("https://arxiv.org/pdf/2005.11401.pdf",)


def test_pubmed_appends_open_pmc_html_after_pdf_url(tmp_path: Path) -> None:
    xml_body = (
        '<?xml version="1.0" encoding="UTF-8"?><PubmedArticleSet>'
        "<PubmedArticle><MedlineCitation><PMID>1</PMID>"
        "<Article><ArticleTitle>Open PMC</ArticleTitle><Language>eng</Language></Article>"
        "</MedlineCitation><PubmedData><ArticleIdList>"
        '<ArticleId IdType="pmc">PMC11223344</ArticleId></ArticleIdList></PubmedData>'
        "</PubmedArticle>"
        "<PubmedArticle><MedlineCitation><PMID>2</PMID>"
        "<Article><ArticleTitle>Closed PubMed</ArticleTitle><Language>eng</Language></Article>"
        "</MedlineCitation><PubmedData><ArticleIdList>"
        '<ArticleId IdType="pubmed">2</ArticleId></ArticleIdList></PubmedData>'
        "</PubmedArticle></PubmedArticleSet>"
    )
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        provider = _provider(scholarly_providers(context), "pubmed")
        http = FakeHttpClient(
            json_responder=lambda _c: {"esearchresult": {"idlist": ["1", "2"]}},
            text_responder=lambda _c: xml_body,
        )
        batch = run_harvest(context, _query(), (provider,), http)
    assert batch.candidates[0].open_download_urls == (
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC11223344/pdf/",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC11223344/",
    )
    assert batch.candidates[1].open_download_urls == ()
