import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import Cancelled, JsonValue, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestProvider,
    HarvestQuery,
    LanguageQueries,
    ProviderHttpError,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m07_scholarly.api import scholarly_providers
from m07_scholarly.selftest.fake_http import FakeHttpClient, HttpCall

KEPT_TITLE: str = "Kept work"
BROKEN_TERM: str = "brokenterm"
LAST_BROKEN_TERM: str = "lastbrokenterm"
ISOLATED_PROVIDERS: tuple[str, ...] = ("openalex", "crossref", "semantic_scholar", "doaj")


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def _provider(context: RuntimeContext, name: str) -> HarvestProvider:
    return next(item for item in scholarly_providers(context) if item.name == name)


def _query(thai_terms: tuple[str, ...], english_terms: tuple[str, ...]) -> HarvestQuery:
    groups = (
        LanguageQueries(
            language="th", academic_queries=thai_terms, book_queries=(), web_queries=()
        ),
        LanguageQueries(
            language="en", academic_queries=english_terms, book_queries=(), web_queries=()
        ),
    )
    return HarvestQuery(
        topic_slug="isolation", language_queries=groups, max_candidates_per_provider_language=5
    )


def _payload(name: str) -> JsonValue:
    kept_url = "https://example.org/kept"
    payloads: dict[str, JsonValue] = {
        "openalex": {"results": [{"id": "https://openalex.org/W1", "display_name": KEPT_TITLE}]},
        "crossref": {"message": {"items": [{"title": [KEPT_TITLE], "URL": kept_url}]}},
        "semantic_scholar": {"data": [{"title": KEPT_TITLE, "url": kept_url}]},
        "doaj": {"results": [{"id": "kept", "bibjson": {"title": KEPT_TITLE}}]},
    }
    return payloads[name]


def _http(name: str, failures: dict[str, Exception]) -> FakeHttpClient:
    def respond(call: HttpCall) -> JsonValue:
        sent_term = call.params.get("search") or call.params.get("query") or call.url.split("/")[-1]
        if sent_term in failures:
            raise failures[sent_term]
        return _payload(name)

    return FakeHttpClient(json_responder=respond)


def _term_warnings(context: RuntimeContext) -> list[tuple[str, dict[str, JsonValue]]]:
    lines = context.logger.log_file.read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in lines]
    return [
        (item["level"], item["payload"])
        for item in records
        if item["event"] == "provider_term_failed" and item["module_id"] == "M07"
    ]


@pytest.mark.parametrize("name", ISOLATED_PROVIDERS)
@pytest.mark.parametrize(
    "failure",
    [
        ProviderHttpError(500, "https://example.org"),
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
    assert len(http.calls) == 3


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


def test_empty_answer_counts_as_success(context: RuntimeContext) -> None:
    def respond(call: HttpCall) -> JsonValue:
        if call.params["query"] == BROKEN_TERM:
            raise ProviderRateLimited(call.url)
        return {"total": 0}

    http = FakeHttpClient(json_responder=respond)
    query = _query((BROKEN_TERM,), ("sociocracy",))
    batch = run_harvest(context, query, (_provider(context, "semantic_scholar"),), http)
    assert batch.provider_statuses[0].status == "ok"
    assert batch.candidates == ()


def test_cancellation_is_never_swallowed(context: RuntimeContext) -> None:
    http = _http("openalex", {BROKEN_TERM: Cancelled("stop")})
    with pytest.raises(Cancelled):
        _provider(context, "openalex").search(_query((BROKEN_TERM,), ("sociocracy",)), http)
    assert len(http.calls) == 1
