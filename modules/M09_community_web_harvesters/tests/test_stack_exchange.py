import json
from collections.abc import Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import override

import pytest
from pydantic import SecretStr

from m02_runtime.api import FakeClock, RuntimeContext, open_runtime, write_secret, write_section
from m02_runtime.contracts import JsonValue, LanguageCode, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
    ProviderResponseInvalid,
)
from m09_community_web.contracts import CommunityProviderSettings
from m09_community_web.providers_stack_exchange import (
    STACK_EXCHANGE_SEARCH_URL,
    StackExchangeProvider,
)


class RecordingHttp(PoliteHttpClient):
    def __init__(self, answers: Mapping[str, JsonValue]) -> None:
        self._answers = answers
        self.calls: list[tuple[str, dict[str, str], dict[str, str] | None]] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        secrets_copy = None if secret_params is None else dict(secret_params)
        self.calls.append((url, dict(params), secrets_copy))
        site = params.get("site", "")
        term = params.get("q", "")
        key = f"{site}|{term}"
        if key in self._answers:
            return self._answers[key]
        if site in self._answers:
            return self._answers[site]
        return self._answers.get(url, {"items": [], "quota_remaining": 100})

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
        self,
        url: str,
        body: Mapping[str, JsonValue],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        raise ProviderResponseInvalid(url)

    @override
    def post_form(
        self,
        url: str,
        form: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        raise ProviderResponseInvalid(url)


def _se_item(
    question_id: int,
    host: str,
    title: str,
    author: str = "Ada Lovelace",
) -> dict[str, JsonValue]:
    return {
        "question_id": question_id,
        "title": title,
        "link": f"https://{host}/questions/{question_id}/sample",
        "owner": {"display_name": author},
        "creation_date": 1704067200,
        "body": "<p>Hybrid <b>retrieval</b> combines BM25 &amp; vectors.</p>",
        "content_license": "CC BY-SA 4.0",
        "tags": ["rag", "bm25"],
    }


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def _query(
    groups: tuple[tuple[LanguageCode, tuple[str, ...]], ...],
    limit: int = 10,
) -> HarvestQuery:
    lang_queries = tuple(
        LanguageQueries(language=lang, academic_queries=(), book_queries=(), web_queries=terms)
        for lang, terms in groups
    )
    return HarvestQuery(
        topic_slug="rag-search",
        language_queries=lang_queries,
        max_candidates_per_provider_language=limit,
    )


def _sample_se_answers() -> dict[str, JsonValue]:
    return {
        "stackoverflow|hybrid rag": {
            "items": [_se_item(1, "stackoverflow.com", "Hybrid &amp; RAG")],
            "quota_remaining": 9999,
        },
        "datascience|hybrid rag": {
            "items": [_se_item(2, "datascience.stackexchange.com", "BM25 fusion")],
            "quota_remaining": 9998,
        },
        "pt.stackoverflow|busca hibrida": {
            "items": [_se_item(3, "pt.stackoverflow.com", "Busca hibrida")],
            "quota_remaining": 9997,
        },
    }


def test_stack_exchange_english_localized_sites_and_secret_params(context: RuntimeContext) -> None:
    write_secret(context, "RAG_FORGE_STACK_EXCHANGE_KEY", SecretStr("se-secret-value-99"))
    write_section(
        context,
        "providers.community",
        CommunityProviderSettings(stack_exchange_sites=("stackoverflow", "datascience")),
    )
    http = RecordingHttp(_sample_se_answers())
    provider = StackExchangeProvider(context)
    query = _query((("en", ("hybrid rag",)), ("pt", ("busca hibrida",)), ("fr", ("recherche",))))
    batch = run_harvest(context, query, (provider,), http)
    assert batch.provider_statuses[0].status == "ok"
    assert [params["site"] for _, params, _ in http.calls] == [
        "stackoverflow",
        "datascience",
        "pt.stackoverflow",
    ]
    assert all(url == STACK_EXCHANGE_SEARCH_URL for url, _, _ in http.calls)
    assert all("key" not in params for _, params, _ in http.calls)
    assert all(secrets == {"key": "se-secret-value-99"} for _, _, secrets in http.calls)
    assert [item.title for item in batch.candidates] == [
        "Hybrid & RAG",
        "BM25 fusion",
        "Busca hibrida",
    ]
    first = batch.candidates[0]
    assert (first.source_kind, first.provider_priority_rank, first.publication_year) == (
        "web_community",
        10,
        2024,
    )
    assert first.authors == ("Ada Lovelace",)
    assert first.license_label == "CC BY-SA 4.0"
    assert first.abstract_or_snippet == "Hybrid retrieval combines BM25 & vectors."
    assert batch.candidates[2].language == "pt"


def test_stack_exchange_honours_backoff_and_stops_at_zero_quota(context: RuntimeContext) -> None:
    fake_clock = FakeClock()
    clocked = replace(context, clock=fake_clock)
    write_section(
        clocked,
        "providers.community",
        CommunityProviderSettings(stack_exchange_sites=("stackoverflow", "datascience", "stats")),
    )
    http = RecordingHttp(
        {
            "stackoverflow|rag": {
                "items": [_se_item(10, "stackoverflow.com", "First")],
                "backoff": 7,
                "quota_remaining": 1,
            },
            "datascience|rag": {
                "items": [_se_item(11, "datascience.stackexchange.com", "Second")],
                "quota_remaining": 0,
            },
            "stats|rag": {
                "items": [_se_item(12, "stats.stackexchange.com", "Should not run")],
                "quota_remaining": 0,
            },
        }
    )
    provider = StackExchangeProvider(clocked)
    batch = run_harvest(clocked, _query((("en", ("rag",)),)), (provider,), http)
    assert batch.provider_statuses[0].status == "ok"
    assert [params["site"] for _, params, _ in http.calls] == ["stackoverflow", "datascience"]
    assert fake_clock.monotonic() >= 7.0
    assert [item.title for item in batch.candidates] == ["First", "Second"]

    second_batch = run_harvest(clocked, _query((("en", ("rag",)),)), (provider,), http)
    assert second_batch.provider_statuses[0].status == "rate_limited"
    assert len(http.calls) == 2


def test_stack_exchange_malformed_payload_reports_error(context: RuntimeContext) -> None:
    write_section(
        context,
        "providers.community",
        CommunityProviderSettings(stack_exchange_sites=("stackoverflow",)),
    )
    http = RecordingHttp({"stackoverflow|rag": {"items": "bad"}})
    batch = run_harvest(
        context, _query((("en", ("rag",)),)), (StackExchangeProvider(context),), http
    )
    assert batch.provider_statuses[0].status == "error"


def test_stack_exchange_all_localized_sites_and_keyless_mode(context: RuntimeContext) -> None:
    http = RecordingHttp(
        {
            "pt.stackoverflow|p": {"items": [_se_item(1, "pt.stackoverflow.com", "PT")]},
            "ru.stackoverflow|r": {"items": [_se_item(2, "ru.stackoverflow.com", "RU")]},
            "es.stackoverflow|e": {"items": [_se_item(3, "es.stackoverflow.com", "ES")]},
            "ja.stackoverflow|j": {"items": [_se_item(4, "ja.stackoverflow.com", "JA")]},
        }
    )
    query = _query((("pt", ("p",)), ("ru", ("r",)), ("es", ("e",)), ("ja", ("j",))))
    batch = run_harvest(context, query, (StackExchangeProvider(context),), http)
    assert batch.provider_statuses[0].status == "ok"
    assert [params["site"] for _, params, _ in http.calls] == [
        "pt.stackoverflow",
        "ru.stackoverflow",
        "es.stackoverflow",
        "ja.stackoverflow",
    ]
    assert all(secrets is None for _, _, secrets in http.calls)
    assert [item.language for item in batch.candidates] == ["pt", "ru", "es", "ja"]
