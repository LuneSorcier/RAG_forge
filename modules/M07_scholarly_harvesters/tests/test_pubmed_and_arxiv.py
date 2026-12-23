from pathlib import Path

import pytest

from m02_runtime.api import open_runtime
from m02_runtime.contracts import JsonValue, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import HarvestProvider, HarvestQuery, LanguageQueries
from m07_scholarly.api import scholarly_providers
from m07_scholarly.selftest.fake_http import FakeHttpClient, HttpCall


def _provider(providers: tuple[HarvestProvider, ...], name: str) -> HarvestProvider:
    for item in providers:
        if item.name == name:
            return item
    pytest.fail(f"Missing provider {name}")


PUBMED_XML_SAMPLE: str = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE PubmedArticleSet PUBLIC "-//NLM//DTD PubMedArticle, 1st January 2026//EN" "https://dtd.nlm.nih.gov/ncbi/pubmed/out/pubmed_260101.dtd">
<PubmedArticleSet>
  <PubmedArticle>
    <MedlineCitation>
      <PMID>39000111</PMID>
      <Article>
        <Journal>
          <JournalIssue>
            <PubDate><Year>2025</Year></PubDate>
          </JournalIssue>
        </Journal>
        <ArticleTitle>Clinical <i>RAG</i> Evaluation in Japan.</ArticleTitle>
        <Abstract>
          <AbstractText Label="BACKGROUND">Retrieval systems assist clinicians.</AbstractText>
          <AbstractText Label="RESULTS">Precision improved significantly.</AbstractText>
        </Abstract>
        <AuthorList>
          <Author><LastName>Sato</LastName><ForeName>Kenji</ForeName></Author>
          <Author><CollectiveName>Tokyo Medical AI Group</CollectiveName></Author>
        </AuthorList>
        <Language>jpn</Language>
      </Article>
    </MedlineCitation>
    <PubmedData>
      <ArticleIdList>
        <ArticleId IdType="pubmed">39000111</ArticleId>
        <ArticleId IdType="doi">10.1000/jmed.2025.001</ArticleId>
        <ArticleId IdType="pmc">PMC11223344</ArticleId>
      </ArticleIdList>
    </PubmedData>
  </PubmedArticle>
</PubmedArticleSet>
"""

ARXIV_ATOM_SAMPLE: str = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2506.06962v3</id>
    <published>2025-06-14T00:40:34Z</published>
    <title>AR-RAG: Autoregressive
      Retrieval Augmentation</title>
    <summary>Context-aware retrieval at each generation step.</summary>
    <author><name>Alice Chen</name></author>
    <author><name>Bob Kim</name></author>
    <arxiv:doi>10.48550/arXiv.2506.06962</arxiv:doi>
    <link href="https://arxiv.org/abs/2506.06962v3" rel="alternate" type="text/html"/>
    <link href="https://arxiv.org/pdf/2506.06962v3"
      rel="related" type="application/pdf" title="pdf"/>
  </entry>
</feed>
"""


def _en_ja_query(topic_slug: str, en_term: str, ja_term: str) -> HarvestQuery:
    return HarvestQuery(
        topic_slug=topic_slug,
        language_queries=(
            LanguageQueries(
                language="en",
                academic_queries=(en_term,),
                book_queries=(),
                web_queries=(),
            ),
            LanguageQueries(
                language="ja",
                academic_queries=(ja_term,),
                book_queries=(),
                web_queries=(),
            ),
        ),
        max_candidates_per_provider_language=5,
    )


def test_pubmed_uses_english_queries_with_language_filters(tmp_path: Path) -> None:
    def json_responder(call: HttpCall) -> JsonValue:
        ids: list[JsonValue] = ["39000111"] if "japanese[la]" in call.params["term"] else []
        return {"esearchresult": {"idlist": ids}}

    query = _en_ja_query(
        "clinical-rag", "clinical retrieval augmented generation", "臨床検索拡張生成"
    )
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        provider = _provider(scholarly_providers(context), "pubmed")
        http = FakeHttpClient(
            json_responder=json_responder, text_responder=lambda _call: PUBMED_XML_SAMPLE
        )
        batch = run_harvest(context, query, (provider,), http)

    esearch_terms = [call.params["term"] for call in http.calls if "esearch" in call.url]
    assert esearch_terms == [
        "clinical retrieval augmented generation",
        "(clinical retrieval augmented generation) AND japanese[la]",
    ]
    assert len([call for call in http.calls if "efetch" in call.url]) == 1
    assert batch.provider_statuses[0].status == "ok"
    candidate = batch.candidates[0]
    assert candidate.provider_name == "pubmed"
    assert candidate.provider_priority_rank == 4
    assert candidate.title == "Clinical RAG Evaluation in Japan."
    assert candidate.authors == ("Kenji Sato", "Tokyo Medical AI Group")
    assert candidate.publication_year == 2025
    assert candidate.doi == "10.1000/jmed.2025.001"
    assert candidate.landing_url == "https://pubmed.ncbi.nlm.nih.gov/39000111/"
    assert candidate.open_download_urls == (
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC11223344/pdf/",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC11223344/",
    )
    assert "BACKGROUND: Retrieval systems assist clinicians." in candidate.abstract_or_snippet
    assert candidate.language == "ja"
    assert candidate.language_from_record is True


def test_pubmed_falls_back_to_prompt_language_and_blocks_xml_entities(tmp_path: Path) -> None:
    query = HarvestQuery(
        topic_slug="prompt-fallback",
        language_queries=(
            LanguageQueries(
                language="ru",
                academic_queries=("гибридный поиск",),
                book_queries=(),
                web_queries=(),
            ),
        ),
        max_candidates_per_provider_language=5,
    )
    entity_bomb = '<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "boom">]><a>&x;</a>'
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        provider = _provider(scholarly_providers(context), "pubmed")
        http = FakeHttpClient(
            json_responder=lambda _call: {"esearchresult": {"idlist": ["1"]}},
            text_responder=lambda _call: entity_bomb,
        )
        batch = run_harvest(context, query, (provider,), http)

    esearch_terms = [call.params["term"] for call in http.calls if "esearch" in call.url]
    assert esearch_terms == ["(гибридный поиск) AND russian[la]"]
    assert batch.provider_statuses[0].status == "error"


def test_arxiv_english_only_and_atom_parsing(tmp_path: Path) -> None:
    query = _en_ja_query("arxiv-rag", "retrieval augmented generation", "検索拡張生成")
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        provider = _provider(scholarly_providers(context), "arxiv")
        http = FakeHttpClient(text_responder=lambda _call: ARXIV_ATOM_SAMPLE)
        batch = run_harvest(context, query, (provider,), http)

    assert provider.supported_languages == frozenset({"en"})
    assert len(http.calls) == 1
    assert http.calls[0].params["search_query"] == (
        "all:retrieval AND all:augmented AND all:generation"
    )
    candidate = batch.candidates[0]
    assert candidate.provider_name == "arxiv"
    assert candidate.provider_priority_rank == 5
    assert candidate.arxiv_id == "2506.06962v3"
    assert candidate.doi == "10.48550/arxiv.2506.06962"
    assert candidate.title == "AR-RAG: Autoregressive Retrieval Augmentation"
    assert candidate.authors == ("Alice Chen", "Bob Kim")
    assert candidate.publication_year == 2025
    assert candidate.open_download_urls == ("https://arxiv.org/pdf/2506.06962v3",)
    assert candidate.language == "en"
    assert candidate.language_from_record is False
