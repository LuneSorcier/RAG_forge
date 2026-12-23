import json
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import Cancelled, JsonValue, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestProvider,
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
    ProviderHttpError,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m08_books_archives.api import book_archive_providers

type Responder = Callable[[str, str], JsonValue]

KEPT_TITLE: str = "Kept book"
BROKEN_TERM: str = "brokenterm"
LAST_BROKEN_TERM: str = "lastbrokenterm"
METADATA_PREFIX: str = "https://archive.org/metadata/"
ISOLATED_PROVIDERS: tuple[str, ...] = (
    "open_library",
    "internet_archive",
    "google_books",
    "doab_oapen",
)


class RespondingHttpClient(PoliteHttpClient):
    def __init__(self, responder: Responder) -> None:
        self._responder = responder
        self.search_terms: list[str] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        if url.startswith(METADATA_PREFIX):
            return {}
        raw_query = params.get("q") or params.get("query") or ""
        term = raw_query.partition(")")[0].removeprefix("(")
        self.search_terms.append(term)
        return self._responder(url, term)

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


def _provider(context: RuntimeContext, name: str) -> HarvestProvider:
    return next(item for item in book_archive_providers(context) if item.name == name)


def _query(thai_terms: tuple[str, ...], english_terms: tuple[str, ...]) -> HarvestQuery:
    groups = (
        LanguageQueries(
            language="th", academic_queries=(), book_queries=thai_terms, web_queries=()
        ),
        LanguageQueries(
            language="en", academic_queries=(), book_queries=english_terms, web_queries=()
        ),
    )
    return HarvestQuery(
        topic_slug="isolation", language_queries=groups, max_candidates_per_provider_language=5
    )


def _payload(name: str) -> JsonValue:
    if name == "open_library":
        return {"docs": [{"key": "/works/OL1W", "title": KEPT_TITLE}]}
    if name == "internet_archive":
        return {"response": {"docs": [{"identifier": "kept", "title": KEPT_TITLE}]}}
    if name == "google_books":
        return {
            "totalItems": 1,
            "items": [
                {
                    "volumeInfo": {
                        "title": KEPT_TITLE,
                        "infoLink": "https://books.google.com/books?id=kept",
                    }
                }
            ],
        }
    return [
        {
            "handle": "20.500.12657/kept",
            "metadata": [{"key": "dc.title", "value": KEPT_TITLE}],
            "bitstreams": [],
        }
    ]


def _http(name: str, failures: dict[str, Exception]) -> RespondingHttpClient:
    def respond(_url: str, term: str) -> JsonValue:
        if term in failures:
            raise failures[term]
        return _payload(name)

    return RespondingHttpClient(respond)


def _term_warnings(context: RuntimeContext) -> list[tuple[str, dict[str, JsonValue]]]:
    lines = context.logger.log_file.read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in lines]
    return [
        (item["level"], item["payload"])
        for item in records
        if item["event"] == "provider_term_failed" and item["module_id"] == "M08"
    ]


@pytest.mark.parametrize("name", ISOLATED_PROVIDERS)
@pytest.mark.parametrize(
    "failure",
    [
        ProviderHttpError(503, "https://example.org"),
        ProviderResponseInvalid("damaged"),
        ProviderTimeout("slow"),
        ProviderRateLimited("busy"),
    ],
    ids=lambda item: type(item).__name__,
)
def test_failing_language_keeps_the_other_language(
    context: RuntimeContext, name: str, failure: Exception
) -> None:
    http = _http(name, {BROKEN_TERM: failure})
    batch = run_harvest(
        context, _query((BROKEN_TERM,), ("sociocracy",)), (_provider(context, name),), http
    )
    assert batch.provider_statuses[0].status == "ok"
    assert [(item.title, item.language) for item in batch.candidates] == [(KEPT_TITLE, "en")]
    assert _term_warnings(context) == [
        (
            "WARNING",
            {"provider": name, "language": "th", "error_class": type(failure).__name__},
        )
    ]


@pytest.mark.parametrize("name", ISOLATED_PROVIDERS)
def test_failing_term_keeps_the_other_terms_of_its_language(
    context: RuntimeContext, name: str
) -> None:
    http = _http(name, {BROKEN_TERM: ProviderTimeout("slow")})
    query = _query((), ("sociocracy", BROKEN_TERM, "holacracy"))
    batch = run_harvest(context, query, (_provider(context, name),), http)
    assert batch.provider_statuses[0].status == "ok"
    assert len(batch.candidates) == 2
    assert http.search_terms == ["sociocracy", BROKEN_TERM, "holacracy"]


@pytest.mark.parametrize("name", ISOLATED_PROVIDERS)
def test_total_failure_raises_the_last_error(context: RuntimeContext, name: str) -> None:
    last_error = ProviderRateLimited("still answered 429")
    failures = {BROKEN_TERM: ProviderTimeout("slow"), LAST_BROKEN_TERM: last_error}
    query = _query((BROKEN_TERM,), (LAST_BROKEN_TERM,))
    provider = _provider(context, name)
    with pytest.raises(ProviderRateLimited) as caught:
        provider.search(query, _http(name, failures))
    assert caught.value is last_error
    batch = run_harvest(context, query, (provider,), _http(name, failures))
    assert batch.provider_statuses[0].status == "rate_limited"
    assert batch.provider_statuses[0].message == "still answered 429"


@pytest.mark.parametrize("name", ISOLATED_PROVIDERS)
def test_cancellation_is_never_swallowed(context: RuntimeContext, name: str) -> None:
    http = _http(name, {BROKEN_TERM: Cancelled("stop")})
    with pytest.raises(Cancelled):
        _provider(context, name).search(_query((BROKEN_TERM,), ("sociocracy",)), http)
    assert http.search_terms == [BROKEN_TERM]
