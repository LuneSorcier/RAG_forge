import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import JsonValue, LanguageCode, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest, user_agent
from m06_harvest_core.contracts import (
    HarvestQuery,
    HarvestSettings,
    LanguageQueries,
    PoliteHttpClient,
    ProviderHttpError,
    ProviderResponseInvalid,
)
from m09_community_web.contracts import CommunityProviderSettings
from m09_community_web.providers_wikipedia import (
    WIKIPEDIA_CONTACT_ERROR,
    WIKIPEDIA_LICENSE,
    WikipediaProvider,
)

type WikiAnswer = JsonValue | ProviderHttpError


class WikiFakeHttp(PoliteHttpClient):
    def __init__(self, answers: Mapping[str, WikiAnswer]) -> None:
        self._answers = answers
        self.calls: list[tuple[str, dict[str, str], dict[str, str]]] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        self.calls.append((url, dict(params), dict(headers or {})))
        answer = self._answers[url]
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


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def _query(language: LanguageCode, terms: tuple[str, ...], limit: int = 5) -> HarvestQuery:
    group = LanguageQueries(
        language=language, academic_queries=terms, book_queries=(), web_queries=()
    )
    return HarvestQuery(
        topic_slug="wiki-test",
        language_queries=(group,),
        max_candidates_per_provider_language=limit,
    )


def _ja_wiki_payload() -> JsonValue:
    return {
        "query": {
            "search": [
                {
                    "title": "情報検索",
                    "snippet": '<span class="searchmatch">情報検索</span>は文書を探す技術。',
                    "timestamp": "2025-11-01T12:00:00Z",
                },
                {
                    "title": "TCP/IP プロトコル",
                    "snippet": "ネットワーク通信規約",
                    "timestamp": "2024-05-02T00:00:00Z",
                },
            ]
        }
    }


def test_wikipedia_japanese_urls_encoding_licence_and_user_agent(context: RuntimeContext) -> None:
    write_section(context, "harvest", HarvestSettings(contact_email="researcher@example.org"))
    ja_url = "https://ja.wikipedia.org/w/api.php"
    http = WikiFakeHttp({ja_url: _ja_wiki_payload()})
    batch = run_harvest(context, _query("ja", ("情報検索",)), (WikipediaProvider(context),), http)
    assert batch.provider_statuses[0].status == "ok"
    assert len(http.calls) == 1
    assert http.calls[0][0] == ja_url
    assert http.calls[0][2]["User-Agent"] == user_agent(context)
    first, second = batch.candidates
    assert (first.source_kind, first.provider_priority_rank, first.publication_year) == (
        "web_page",
        12,
        2025,
    )
    assert (first.license_label, first.language, first.language_from_record) == (
        WIKIPEDIA_LICENSE,
        "ja",
        True,
    )
    assert first.abstract_or_snippet == "情報検索 は文書を探す技術。"
    assert first.landing_url == "https://ja.wikipedia.org/wiki/%E6%83%85%E5%A0%B1%E6%A4%9C%E7%B4%A2"
    assert first.open_download_urls == (
        "https://ja.wikipedia.org/api/rest_v1/page/html/%E6%83%85%E5%A0%B1%E6%A4%9C%E7%B4%A2",
    )
    assert second.landing_url == (
        "https://ja.wikipedia.org/wiki/TCP%2FIP_%E3%83%97%E3%83%AD%E3%83%88%E3%82%B3%E3%83%AB"
    )
    assert second.open_download_urls == (
        "https://ja.wikipedia.org/api/rest_v1/page/html/"
        "TCP%2FIP_%E3%83%97%E3%83%AD%E3%83%88%E3%82%B3%E3%83%AB",
    )


def test_wikipedia_403_becomes_contact_email_error(context: RuntimeContext) -> None:
    en_url = "https://en.wikipedia.org/w/api.php"
    http = WikiFakeHttp({en_url: ProviderHttpError(403, en_url)})
    batch = run_harvest(context, _query("en", ("retrieval",)), (WikipediaProvider(context),), http)
    status = batch.provider_statuses[0]
    assert status.status == "error"
    assert status.message == WIKIPEDIA_CONTACT_ERROR
    assert status.message == "Wikipedia asks for a contact email: set harvest.contact_email"


def test_wikipedia_disabled_is_skipped_unconfigured(context: RuntimeContext) -> None:
    write_section(
        context, "providers.community", CommunityProviderSettings(wikipedia_enabled=False)
    )
    http = WikiFakeHttp({})
    batch = run_harvest(context, _query("en", ("retrieval",)), (WikipediaProvider(context),), http)
    assert batch.provider_statuses[0].status == "skipped_unconfigured"
    assert http.calls == []


def _en_wiki_payload() -> JsonValue:
    return {
        "query": {
            "search": [
                {
                    "title": "Sea pineapple",
                    "snippet": "Halocynthia roretzi is an edible ascidian.",
                    "timestamp": "2025-05-01T00:00:00Z",
                }
            ]
        }
    }


def test_wikipedia_falls_back_to_web_queries_when_academic_empty(context: RuntimeContext) -> None:
    en_url = "https://en.wikipedia.org/w/api.php"
    http = WikiFakeHttp({en_url: _en_wiki_payload()})
    fallback_query = HarvestQuery(
        topic_slug="wiki-fallback",
        language_queries=(
            LanguageQueries(
                language="en",
                academic_queries=(),
                book_queries=(),
                web_queries=("Halocynthia roretzi", "sea pineapple"),
            ),
            LanguageQueries(
                language="en",
                academic_queries=("   ",),
                book_queries=(),
                web_queries=("ascidian farming",),
            ),
            LanguageQueries(
                language="en",
                academic_queries=("primary academic term",),
                book_queries=(),
                web_queries=("ignored web term",),
            ),
        ),
        max_candidates_per_provider_language=5,
    )
    batch = run_harvest(context, fallback_query, (WikipediaProvider(context),), http)
    assert batch.provider_statuses[0].status == "ok"
    assert [call[1]["srsearch"] for call in http.calls] == [
        "Halocynthia roretzi",
        "sea pineapple",
        "ascidian farming",
        "primary academic term",
    ]
    assert len(batch.candidates) >= 1
