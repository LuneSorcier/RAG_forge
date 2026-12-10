import base64
import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import override

import pytest
from pydantic import SecretStr

from m02_runtime.api import RuntimeContext, open_runtime, write_secret
from m02_runtime.contracts import JsonValue, LanguageCode, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
    ProviderResponseInvalid,
)
from m09_community_web.providers_reddit import (
    REDDIT_OAUTH_URL,
    REDDIT_SEARCH_URL,
    RedditProvider,
)


class RedditFakeHttp(PoliteHttpClient):
    def __init__(self, token_payload: JsonValue, search_payload: JsonValue) -> None:
        self._token_payload = token_payload
        self._search_payload = search_payload
        self.token_calls: list[tuple[str, dict[str, str], dict[str, str]]] = []
        self.search_calls: list[tuple[str, dict[str, str], dict[str, str]]] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        self.search_calls.append((url, dict(params), dict(headers or {})))
        return self._search_payload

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
        self.token_calls.append((url, dict(form), dict(headers or {})))
        return self._token_payload


def _reddit_child(post_id: str, title: str, author: str = "rag_researcher") -> dict[str, JsonValue]:
    return {
        "kind": "t3",
        "data": {
            "id": post_id,
            "title": title,
            "author": author,
            "selftext": "Discussion of BM25 and dense vector fusion.",
            "permalink": f"/r/MachineLearning/comments/{post_id}/thread/",
            "url": f"https://www.reddit.com/r/MachineLearning/comments/{post_id}/thread/",
            "created_utc": 1710000000.0,
            "subreddit_name_prefixed": "r/MachineLearning",
        },
    }


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def _query(terms: tuple[str, ...], language: LanguageCode = "en", limit: int = 5) -> HarvestQuery:
    group = LanguageQueries(
        language=language, academic_queries=(), book_queries=(), web_queries=terms
    )
    return HarvestQuery(
        topic_slug="rag",
        language_queries=(group,),
        max_candidates_per_provider_language=limit,
    )


def test_reddit_without_credentials_is_skipped(context: RuntimeContext) -> None:
    http = RedditFakeHttp({"access_token": "unused"}, {"data": {"children": []}})
    batch = run_harvest(context, _query(("hybrid search",)), (RedditProvider(context),), http)
    assert batch.provider_statuses[0].status == "skipped_unconfigured"
    assert batch.candidates == ()
    assert http.token_calls == []
    assert http.search_calls == []

    write_secret(context, "RAG_FORGE_REDDIT_CLIENT_ID", SecretStr("only-id"))
    partial = run_harvest(context, _query(("hybrid search",)), (RedditProvider(context),), http)
    assert partial.provider_statuses[0].status == "skipped_unconfigured"
    assert http.token_calls == []


def test_reddit_oauth_and_thread_parsing(context: RuntimeContext) -> None:
    write_secret(context, "RAG_FORGE_REDDIT_CLIENT_ID", SecretStr("reddit-id-test"))
    write_secret(context, "RAG_FORGE_REDDIT_CLIENT_SECRET", SecretStr("reddit-sec-test"))
    children: list[JsonValue] = [
        _reddit_child("p1", "Thread 1"),
        _reddit_child("p2", "Thread 2", author="[deleted]"),
    ]
    http = RedditFakeHttp(
        {"access_token": "bearer-token-xyz", "token_type": "bearer"},
        {"kind": "Listing", "data": {"children": children}},
    )
    provider = RedditProvider(context)
    batch = run_harvest(context, _query(("hybrid search", "vector db")), (provider,), http)
    assert batch.provider_statuses[0].status == "ok"
    assert len(http.token_calls) == 1
    token_url, token_form, token_headers = http.token_calls[0]
    expected_basic = base64.b64encode(b"reddit-id-test:reddit-sec-test").decode("ascii")
    assert token_url == REDDIT_OAUTH_URL
    assert token_form == {"grant_type": "client_credentials"}
    assert token_headers["Authorization"] == f"Basic {expected_basic}"
    assert len(http.search_calls) == 2
    assert all(url == REDDIT_SEARCH_URL for url, _, _ in http.search_calls)
    assert all(
        headers["Authorization"] == "Bearer bearer-token-xyz" for _, _, headers in http.search_calls
    )
    assert len(batch.candidates) == 2
    assert batch.candidates[0].source_kind == "web_community"
    assert batch.candidates[0].provider_priority_rank == 11
    assert batch.candidates[0].authors == ("rag_researcher",)
    assert batch.candidates[1].authors == ()
    assert (
        batch.candidates[0].landing_url
        == "https://www.reddit.com/r/MachineLearning/comments/p1/thread/"
    )
    assert batch.candidates[0].open_download_urls == (batch.candidates[0].landing_url,)
    assert batch.candidates[0].publication_year == 2024


def test_reddit_invalid_token_payload_reports_error(context: RuntimeContext) -> None:
    write_secret(context, "RAG_FORGE_REDDIT_CLIENT_ID", SecretStr("id-only"))
    write_secret(context, "RAG_FORGE_REDDIT_CLIENT_SECRET", SecretStr("sec-only"))
    http = RedditFakeHttp({"error": "invalid_grant"}, {})
    batch = run_harvest(context, _query(("rag",)), (RedditProvider(context),), http)
    assert batch.provider_statuses[0].status == "error"
