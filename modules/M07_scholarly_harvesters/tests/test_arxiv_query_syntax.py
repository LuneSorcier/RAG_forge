from pathlib import Path

import pytest

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import HarvestQuery, LanguageQueries
from m07_scholarly.api import scholarly_providers
from m07_scholarly.selftest.fake_http import FakeHttpClient

EMPTY_FEED: str = '<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>'


def _sent_queries(root: Path, terms: tuple[str, ...]) -> list[str]:
    group = LanguageQueries(language="en", academic_queries=terms, book_queries=(), web_queries=())
    query = HarvestQuery(
        topic_slug="arxiv-syntax",
        language_queries=(group,),
        max_candidates_per_provider_language=5,
    )
    http = FakeHttpClient(text_responder=lambda _call: EMPTY_FEED)
    with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
        provider = next(item for item in scholarly_providers(context) if item.name == "arxiv")
        batch = run_harvest(context, query, (provider,), http)
    assert batch.provider_statuses[0].status == "ok"
    return [call.params["search_query"] for call in http.calls]


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        ("sociocracy", "all:sociocracy"),
        (" hybrid   retrieval ", "all:hybrid AND all:retrieval"),
        ('"dynamic governance" survey', 'all:"dynamic governance" AND all:survey'),
        ('"sociocracy"', "all:sociocracy"),
        ("retrieval-augmented generation", 'all:"retrieval augmented" AND all:generation'),
        (
            "governance of schools and the public sector",
            "all:governance AND all:schools AND all:public AND all:sector",
        ),
        ("sociocracy: theory (practice)", "all:sociocracy AND all:theory AND all:practice"),
        ("sociocracy OR holacracy", "all:sociocracy OR all:holacracy"),
        ("sociocracy AND NOT holacracy", "all:sociocracy ANDNOT all:holacracy"),
        ("AND sociocracy OR", "all:sociocracy"),
        ('unbalanced "quote here', "all:unbalanced AND all:quote AND all:here"),
        ("the who", "all:who"),
        ("to the", "all:to AND all:the"),
    ],
)
def test_every_word_carries_the_field_prefix(tmp_path: Path, term: str, expected: str) -> None:
    assert _sent_queries(tmp_path, (term,)) == [expected]


def test_terms_without_words_send_no_request(tmp_path: Path) -> None:
    assert _sent_queries(tmp_path, ("  ", '""', "?!", "AND")) == []


def test_long_sentences_keep_only_the_leading_concepts(tmp_path: Path) -> None:
    sentence = "sociocracy governance implementation in public administration bodies worldwide"
    assert _sent_queries(tmp_path, (sentence,)) == [
        "all:sociocracy AND all:governance AND all:implementation"
        " AND all:public AND all:administration"
    ]
