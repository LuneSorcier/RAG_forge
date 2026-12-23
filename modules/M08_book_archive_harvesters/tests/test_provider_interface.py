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
    ProviderHttpError,
    ProviderResponseInvalid,
)
from m08_books_archives.api import book_archive_providers

OL_URL: str = "https://openlibrary.org/search.json"
IA_URL: str = "https://archive.org/advancedsearch.php"
META_URL: str = "https://archive.org/metadata"
type Answer = JsonValue | ProviderHttpError


class CannedHttpClient(PoliteHttpClient):
    def __init__(self, answers: Mapping[str, Answer]) -> None:
        self._answers = answers
        self.requested: list[tuple[str, dict[str, str]]] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        self.requested.append((url, dict(params)))
        query = params.get("q", "")
        answer = self._answers.get(f"{url}|{query}", self._answers.get(url))
        if isinstance(answer, ProviderHttpError):
            raise answer
        return answer

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        return json.dumps(self.get_json(url, params))

    @override
    def post_json(
        self, url: str, body: Mapping[str, JsonValue], headers: Mapping[str, str] | None = None
    ) -> JsonValue:
        raise ProviderResponseInvalid(url)

    @override
    def post_form(
        self, url: str, form: Mapping[str, str], headers: Mapping[str, str] | None = None
    ) -> JsonValue:
        raise ProviderResponseInvalid(url)


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def _query(terms: tuple[str, ...], limit: int = 5, language: LanguageCode = "en") -> HarvestQuery:
    group = LanguageQueries(
        language=language, academic_queries=(), book_queries=terms, web_queries=()
    )
    return HarvestQuery(
        topic_slug="t", language_queries=(group,), max_candidates_per_provider_language=limit
    )


def _harvest(
    context: RuntimeContext, query: HarvestQuery, http: CannedHttpClient, index: int
) -> HarvestBatch:
    provider = book_archive_providers(context)[index]
    return run_harvest(context, query, (provider,), http)


def _ol_doc(number: int, language: JsonValue = None) -> JsonValue:
    document: dict[str, JsonValue] = {"key": f"/works/OL{number}W", "title": f"Book {number}"}
    if language is not None:
        document["language"] = language
    return document


def _ia_item(identifier: str) -> JsonValue:
    return {"identifier": identifier, "title": f"Item {identifier}", "date": ["x", "1999"]}


def _ia_files(name: str) -> JsonValue:
    return {
        "files": [
            {"name": f"/{name}.pdf", "format": "Text PDF"},
            {"name": f"{name}_lcp.pdf", "format": "LCP Encrypted PDF"},
            {"name": f"{name}.epub", "format": "EPUB", "private": "true"},
        ]
    }


def test_empty_queries_make_no_requests(context: RuntimeContext) -> None:
    http = CannedHttpClient({})
    empty = HarvestQuery(
        topic_slug="t", language_queries=(), max_candidates_per_provider_language=3
    )
    for index in (0, 1):
        assert _harvest(context, empty, http, index).candidates == ()
        assert _harvest(context, _query(("", "   ")), http, index).candidates == ()
    assert http.requested == []


def test_open_library_round_robin_and_parentheses(context: RuntimeContext) -> None:
    http = CannedHttpClient(
        {
            f"{OL_URL}|(a OR b) language:eng": {"docs": [_ol_doc(1), _ol_doc(2), _ol_doc(3)]},
            f"{OL_URL}|(c) language:eng": {"docs": [_ol_doc(4), _ol_doc(5)]},
        }
    )
    batch = _harvest(context, _query(("a OR b", "c"), limit=3), http, 0)
    assert [item.title for item in batch.candidates] == ["Book 1", "Book 4", "Book 2"]
    assert [params["q"] for _, params in http.requested] == [
        "(a OR b) language:eng",
        "(c) language:eng",
    ]


@pytest.mark.parametrize("payload", [["not", "object"], {"numFound": 0}, {"docs": "x"}])
def test_open_library_malformed_payload_is_error(
    context: RuntimeContext, payload: JsonValue
) -> None:
    batch = _harvest(context, _query(("a",)), CannedHttpClient({OL_URL: payload}), 0)
    assert batch.provider_statuses[0].status == "error"


def test_open_library_missing_and_unknown_languages(context: RuntimeContext) -> None:
    docs: JsonValue = [_ol_doc(1), _ol_doc(2, ["klingon"]), _ol_doc(3, ["en-US"])]
    batch = _harvest(
        context, _query(("a",), language="ru"), CannedHttpClient({OL_URL: {"docs": docs}}), 0
    )
    observed = [(item.language, item.language_from_record) for item in batch.candidates]
    assert observed == [("ru", False), (None, True), ("en", True)]


@pytest.mark.parametrize(
    "payload",
    [{"total": 0}, {"items": []}, {"response": None}, {"response": {"docs": None}}, "junk"],
)
def test_archive_malformed_search_is_error(context: RuntimeContext, payload: JsonValue) -> None:
    batch = _harvest(context, _query(("a",)), CannedHttpClient({IA_URL: payload}), 1)
    assert batch.provider_statuses[0].status == "error"


def test_archive_skips_dark_item_and_filters_links(context: RuntimeContext) -> None:
    items: JsonValue = [
        {"identifier": "untitled"},
        _ia_item("dark"),
        _ia_item("ok1"),
        _ia_item("ok2"),
    ]
    http = CannedHttpClient(
        {
            IA_URL: {"response": {"docs": items}},
            f"{META_URL}/dark": ProviderHttpError(404, f"{META_URL}/dark"),
            f"{META_URL}/ok1": _ia_files("ok1"),
            f"{META_URL}/ok2": _ia_files("ok2"),
        }
    )
    batch = _harvest(context, _query(("a",), limit=1), http, 1)
    assert batch.provider_statuses[0].status == "ok"
    assert [item.title for item in batch.candidates] == ["Item ok1"]
    assert batch.candidates[0].open_download_urls == ("https://archive.org/download/ok1/ok1.pdf",)
    assert batch.candidates[0].publication_year == 1999
    metadata_calls = [url for url, _ in http.requested if url.startswith(META_URL)]
    assert metadata_calls == [f"{META_URL}/dark", f"{META_URL}/ok1"]


def test_archive_item_without_files_has_no_links(context: RuntimeContext) -> None:
    http = CannedHttpClient(
        {IA_URL: {"response": {"docs": [_ia_item("bare")]}}, f"{META_URL}/bare": {}}
    )
    batch = _harvest(context, _query(("a",)), http, 1)
    assert batch.provider_statuses[0].status == "ok"
    assert batch.candidates[0].open_download_urls == ()
