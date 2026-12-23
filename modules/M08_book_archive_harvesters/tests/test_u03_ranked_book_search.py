import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import JsonValue, LanguageCode, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestBatch,
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
    ProviderResponseInvalid,
)
from m08_books_archives.api import book_archive_providers
from m08_books_archives.providers_internet_archive import (
    ARCHIVE_FIELDS,
    ARCHIVE_SEARCH_URL,
    archive_search_request,
)
from m08_books_archives.providers_open_library import (
    OPEN_LIBRARY_FIELDS,
    open_library_request,
)

OPEN_LIBRARY_URL: str = "https://openlibrary.org/search.json"
ADVANCED_SEARCH_URL: str = "https://archive.org/advancedsearch.php"
METADATA_URL: str = "https://archive.org/metadata"
EXPECTED_OPEN_LIBRARY_FIELD_SET: frozenset[str] = frozenset(
    {
        "key",
        "title",
        "subtitle",
        "author_name",
        "first_publish_year",
        "isbn",
        "language",
        "ebook_access",
        "first_sentence",
        "ia",
        "edition_count",
        "ratings_average",
    }
)
EXPECTED_ARCHIVE_FIELD_SET: frozenset[str] = frozenset(
    {"identifier", "title", "creator", "date", "language", "licenseurl", "description", "isbn"}
)


class RecordingHttpClient(PoliteHttpClient):
    def __init__(self, responses: Mapping[str, JsonValue]) -> None:
        self._responses = dict(responses)
        self.calls: list[tuple[str, dict[str, str]]] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (headers, secret_params)
        self.calls.append((url, dict(params)))
        return self._responses[url]

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        return json.dumps(self.get_json(url, params, headers, secret_params))

    @override
    def post_json(
        self, url: str, body: Mapping[str, JsonValue], headers: Mapping[str, str] | None = None
    ) -> JsonValue:
        _ = (body, headers)
        raise ProviderResponseInvalid(url)

    @override
    def post_form(
        self, url: str, form: Mapping[str, str], headers: Mapping[str, str] | None = None
    ) -> JsonValue:
        _ = (form, headers)
        raise ProviderResponseInvalid(url)


@pytest.fixture
def runtime_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def _book_query(
    terms: tuple[str, ...], language: LanguageCode = "en", limit: int = 10
) -> HarvestQuery:
    group = LanguageQueries(
        language=language, academic_queries=(), book_queries=terms, web_queries=()
    )
    return HarvestQuery(
        topic_slug="sociocracy",
        language_queries=(group,),
        max_candidates_per_provider_language=limit,
    )


def _run_provider(
    context: RuntimeContext,
    provider_index: int,
    query: HarvestQuery,
    http: RecordingHttpClient,
) -> HarvestBatch:
    provider = book_archive_providers(context)[provider_index]
    return run_harvest(context, query, (provider,), http)


def _log_events(context: RuntimeContext, event_name: str) -> list[dict[str, JsonValue]]:
    lines = context.logger.log_file.read_text(encoding="utf-8").splitlines()
    matched: list[dict[str, JsonValue]] = []
    for line in lines:
        record = json.loads(line)
        if record["event"] == event_name:
            matched.append(record["payload"])
    return matched


def test_open_library_requests_ia_edition_count_and_ratings_and_populates_urls(
    runtime_context: RuntimeContext,
) -> None:
    assert frozenset(OPEN_LIBRARY_FIELDS.split(",")) == EXPECTED_OPEN_LIBRARY_FIELD_SET
    url, params = open_library_request("sociocracy", "en", 5)
    assert url == OPEN_LIBRARY_URL
    assert frozenset(params["fields"].split(",")) == EXPECTED_OPEN_LIBRARY_FIELD_SET
    public_work: dict[str, JsonValue] = {
        "key": "/works/OL900W",
        "title": "Many Voices One Song",
        "author_name": ["Ted J. Rau", "Jerry Koch-Gonzalez"],
        "first_publish_year": 2018,
        "isbn": ["9781949183009"],
        "language": ["eng"],
        "ebook_access": "public",
        "ia": ["many_voices_one_song_2018"],
        "edition_count": 14,
        "ratings_average": 4.7,
    }
    http = RecordingHttpClient({OPEN_LIBRARY_URL: {"docs": [public_work]}})
    batch = _run_provider(runtime_context, 0, _book_query(("sociocracy",)), http)
    assert batch.provider_statuses[0].status == "ok"
    assert len(batch.candidates) == 1
    assert "ia" in http.calls[0][1]["fields"].split(",")
    assert batch.candidates[0].open_download_urls == (
        "https://archive.org/download/many_voices_one_song_2018/many_voices_one_song_2018.pdf",
        "https://archive.org/details/many_voices_one_song_2018",
    )


def test_open_library_sorts_by_edition_count_descending_preserving_ties(
    runtime_context: RuntimeContext,
) -> None:
    docs: list[JsonValue] = [
        {"key": "/works/OL1W", "title": "Obscure Single", "edition_count": 1},
        {"key": "/works/OL2W", "title": "Missing Count"},
        {"key": "/works/OL3W", "title": "Canonical First", "edition_count": 42},
        {"key": "/works/OL4W", "title": "Bool Count", "edition_count": True},
        {"key": "/works/OL5W", "title": "Mid Edition", "edition_count": 7},
        {"key": "/works/OL6W", "title": "Canonical Second", "edition_count": 42},
        {"key": "/works/OL7W", "title": "Negative Count", "edition_count": -3},
    ]
    http = RecordingHttpClient({OPEN_LIBRARY_URL: {"docs": docs}})
    batch = _run_provider(runtime_context, 0, _book_query(("sociocracy",), limit=7), http)
    assert [item.title for item in batch.candidates] == [
        "Canonical First",
        "Canonical Second",
        "Mid Edition",
        "Obscure Single",
        "Missing Count",
        "Bool Count",
        "Negative Count",
    ]


def test_open_library_normalizes_long_terms_and_preserves_language_clause(
    runtime_context: RuntimeContext,
) -> None:
    long_english = "Implementing Governance Innovations: A Handbook on Sociocracy"
    _, eng_params = open_library_request(long_english, "en", 5)
    assert eng_params["q"].endswith(" language:eng")
    inner_eng = eng_params["q"].removesuffix(" language:eng").strip("()")
    assert len(inner_eng.split()) <= 5
    assert "Sociocracy" in inner_eng
    assert ":" not in inner_eng
    long_russian = "информационный поиск в больших библиотеках и открытых научных архивах"
    _, rus_params = open_library_request(long_russian, "ru", 5)
    assert rus_params["q"].endswith(" language:rus")
    inner_rus = rus_params["q"].removesuffix(" language:rus").strip("()")
    assert len(inner_rus.split()) <= 5
    http = RecordingHttpClient({OPEN_LIBRARY_URL: {"docs": []}})
    _run_provider(runtime_context, 0, _book_query((long_english, "() : ")), http)
    assert len(http.calls) == 1
    normalized_events = _log_events(runtime_context, "query_term_normalized")
    assert len(normalized_events) == 1
    assert normalized_events[0]["provider"] == "open_library"


def test_internet_archive_uses_ranked_advancedsearch_endpoint() -> None:
    assert ARCHIVE_SEARCH_URL == ADVANCED_SEARCH_URL
    assert frozenset(ARCHIVE_FIELDS.split(",")) == EXPECTED_ARCHIVE_FIELD_SET
    url, params = archive_search_request(
        "Sociocracy and Dynamic Governance in Public Sector Organizations", "en", 8
    )
    assert url == ADVANCED_SEARCH_URL
    assert params["output"] == "json"
    assert params["rows"] == "8"
    assert params["sort[]"] == "downloads desc"
    assert frozenset(params["fl[]"].split(",")) == EXPECTED_ARCHIVE_FIELD_SET
    assert "AND mediatype:texts AND language:(eng OR English)" in params["q"]
    inner_query = params["q"].split(") AND mediatype:texts", 1)[0].lstrip("(")
    assert len(inner_query.split()) <= 5


def _advancedsearch_sample_responses() -> dict[str, JsonValue]:
    return {
        ADVANCED_SEARCH_URL: {
            "responseHeader": {"status": 0},
            "response": {
                "numFound": 2,
                "start": 0,
                "docs": [
                    {
                        "identifier": "many_voices_es",
                        "title": "Muchas Voces Una Cancion",
                        "creator": "Ted J. Rau & Jerry Koch-Gonzalez",
                        "date": "2020-03-24T00:00:00Z",
                        "language": "spa",
                        "licenseurl": "https://creativecommons.org/licenses/by-nc-sa/4.0/",
                        "description": "Guia de sociocracia",
                        "isbn": "978-1-949183-03-0",
                    }
                ],
            },
        },
        f"{METADATA_URL}/many_voices_es": {
            "metadata": {"identifier": "many_voices_es"},
            "files": [{"name": "many_voices_es.pdf", "format": "Text PDF"}],
        },
    }


def test_internet_archive_parses_advancedsearch_response_docs(
    runtime_context: RuntimeContext,
) -> None:
    http = RecordingHttpClient(_advancedsearch_sample_responses())
    batch = _run_provider(runtime_context, 1, _book_query(("sociocracy",), "es", limit=5), http)
    assert batch.provider_statuses[0].status == "ok"
    assert len(batch.candidates) == 1
    candidate = batch.candidates[0]
    assert candidate.title == "Muchas Voces Una Cancion"
    assert candidate.isbn == "9781949183030"
    assert candidate.language == "es"
    assert candidate.open_download_urls == (
        "https://archive.org/download/many_voices_es/many_voices_es.pdf",
    )


@pytest.mark.parametrize(
    "payload",
    [
        "not-an-object",
        {"items": []},
        {"response": None},
        {"response": []},
        {"response": {}},
        {"response": {"docs": "invalid"}},
    ],
)
def test_internet_archive_rejects_malformed_advancedsearch_payloads(
    runtime_context: RuntimeContext, payload: JsonValue
) -> None:
    http = RecordingHttpClient({ADVANCED_SEARCH_URL: payload})
    batch = _run_provider(runtime_context, 1, _book_query(("sociocracy",)), http)
    assert http.calls
    assert http.calls[0][0] == ADVANCED_SEARCH_URL
    assert batch.provider_statuses[0].status == "error"
