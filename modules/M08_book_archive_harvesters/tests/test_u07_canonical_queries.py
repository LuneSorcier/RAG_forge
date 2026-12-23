import json
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import JsonValue, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestProvider,
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m08_books_archives.api import book_archive_providers

ALL_BOOK_PROVIDERS: tuple[str, ...] = (
    "open_library",
    "internet_archive",
    "google_books",
    "doab_oapen",
)
ARCHIVE_METADATA_PREFIX: str = "https://archive.org/metadata/"


class RoutingHttp(PoliteHttpClient):
    def __init__(self, responder: Callable[[str, dict[str, str]], JsonValue]) -> None:
        self._responder = responder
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
        copied = dict(params)
        if not url.startswith(ARCHIVE_METADATA_PREFIX):
            self.calls.append((url, copied))
        return self._responder(url, copied)

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        _ = (params, headers, secret_params)
        raise ProviderResponseInvalid(url)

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
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def _provider(context: RuntimeContext, name: str) -> HarvestProvider:
    return next(item for item in book_archive_providers(context) if item.name == name)


def _success_payload(provider_name: str, title: str) -> JsonValue:
    if provider_name == "open_library":
        return {"docs": [{"key": "/works/OL99W", "title": title, "language": ["eng"]}]}
    if provider_name == "internet_archive":
        return {"response": {"docs": [{"identifier": "mv-1", "title": title, "language": "eng"}]}}
    if provider_name == "google_books":
        return {
            "totalItems": 1,
            "items": [
                {
                    "volumeInfo": {
                        "title": title,
                        "language": "en",
                        "infoLink": "https://books.google.com/books?id=mv-1",
                    }
                }
            ],
        }
    return [
        {
            "handle": "20.500.12657/99999",
            "metadata": [
                {"key": "dc.title", "value": title},
                {"key": "dc.language", "value": "en"},
            ],
            "bitstreams": [],
        }
    ]


def _query_text(params: Mapping[str, str]) -> str:
    return params.get("q") or params.get("query") or ""


@pytest.mark.parametrize("name", ALL_BOOK_PROVIDERS)
def test_all_book_providers_query_deduped_canonical_work_queries(
    context: RuntimeContext, name: str
) -> None:
    def respond(url: str, params: dict[str, str]) -> JsonValue:
        if url.startswith(ARCHIVE_METADATA_PREFIX):
            return {}
        return _success_payload(name, f"Hit for {_query_text(params)}")

    http = RoutingHttp(respond)
    query = HarvestQuery(
        topic_slug="sociocracy",
        language_queries=(
            LanguageQueries(
                language="pt",
                academic_queries=(),
                book_queries=("sociocracia",),
                web_queries=(),
            ),
        ),
        canonical_work_queries=(
            "Many Voices One Song",
            "many voices one song",
            "Sociocracia",
            "We the People John Buck",
        ),
        max_candidates_per_provider_language=5,
    )
    batch = run_harvest(context, query, (_provider(context, name),), http)
    assert batch.provider_statuses[0].status == "ok"
    assert len(http.calls) == 3
    queried_texts = [_query_text(params) for _, params in http.calls]
    assert any("Many Voices One Song" in text for text in queried_texts)
    assert any("We the People John Buck" in text for text in queried_texts)
    canonical_calls = [params for _, params in http.calls[1:]]
    for params in canonical_calls:
        assert "langRestrict" not in params
        assert "language:" not in _query_text(params)


@pytest.mark.parametrize("name", ALL_BOOK_PROVIDERS)
def test_canonical_work_query_error_is_isolated(context: RuntimeContext, name: str) -> None:
    def respond(url: str, params: dict[str, str]) -> JsonValue:
        if url.startswith(ARCHIVE_METADATA_PREFIX):
            return {}
        if "Broken Work" in _query_text(params):
            raise ProviderTimeout("slow")
        return _success_payload(name, "Many Voices One Song")

    http = RoutingHttp(respond)
    query = HarvestQuery(
        topic_slug="sociocracy",
        language_queries=(),
        canonical_work_queries=("Broken Work", "Many Voices One Song"),
        max_candidates_per_provider_language=5,
    )
    batch = run_harvest(context, query, (_provider(context, name),), http)
    assert batch.provider_statuses[0].status == "ok"
    assert [item.title for item in batch.candidates] == ["Many Voices One Song"]
    log_records = [
        json.loads(line)
        for line in context.logger.log_file.read_text(encoding="utf-8").splitlines()
    ]
    warnings = [
        item["payload"]
        for item in log_records
        if item["event"] == "provider_term_failed" and item["module_id"] == "M08"
    ]
    assert warnings == [
        {"provider": name, "language": "canonical", "error_class": "ProviderTimeout"}
    ]
