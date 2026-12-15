import json
from collections.abc import Mapping
from typing import override

import pytest
from ddgs.exceptions import DDGSException, RatelimitException, TimeoutException

from m02_runtime.api import FakeClock
from m02_runtime.contracts import JsonValue
from m06_harvest_core.contracts import (
    PoliteHttpClient,
    ProviderHttpError,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m09_community_web.api import (
    DdgsBackend,
    ExaBackend,
    SearxngBackend,
    TavilyBackend,
)
from m09_community_web.backends_ddgs import DdgsClient
from m09_community_web.contracts import BackendQuotaExhausted, WebResult

type HttpOutcome = JsonValue | Exception


class StubHttp(PoliteHttpClient):
    def __init__(self, outcomes: Mapping[str, HttpOutcome]) -> None:
        self._outcomes = outcomes
        self.get_calls: list[tuple[str, dict[str, str], dict[str, str]]] = []
        self.post_calls: list[tuple[str, dict[str, JsonValue], dict[str, str]]] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        self.get_calls.append((url, dict(params), dict(headers or {})))
        outcome = self._outcomes[url]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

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
        self.post_calls.append((url, dict(body), dict(headers or {})))
        outcome = self._outcomes[url]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    @override
    def post_form(
        self,
        url: str,
        form: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        raise ProviderResponseInvalid(url)


class StubDdgsClient(DdgsClient):
    def __init__(self, outcome: tuple[Mapping[str, str], ...] | Exception) -> None:
        self._outcome = outcome
        self.calls: list[tuple[str, str, int]] = []

    @override
    def text(self, query: str, region: str, max_results: int) -> tuple[Mapping[str, str], ...]:
        self.calls.append((query, region, max_results))
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


def test_tavily_exa_and_searxng_adapters() -> None:
    http = StubHttp(
        {
            "https://api.tavily.com/search": {
                "results": [
                    {"url": "https://tav.example/1", "title": "Tav 1", "content": "Snippet 1"}
                ]
            },
            "https://api.exa.ai/search": {
                "results": [
                    {"url": "https://exa.example/1", "title": "Exa 1", "highlights": ["Hi 1"]}
                ]
            },
            "https://searx.local/search": {
                "results": [{"url": "https://srx.example/1", "title": "Srx 1", "content": "Body 1"}]
            },
        }
    )
    tavily = TavilyBackend("tavily-secret-k")
    exa = ExaBackend("exa-secret-k")
    searxng = SearxngBackend("https://searx.local/")
    assert tavily.supports_operators is False
    assert exa.supports_operators is False
    assert searxng.supports_operators is True

    tav_results = tavily.search("hybrid search", "ja", 5, http)
    exa_results = exa.search("hybrid search", "ja", 5, http)
    srx_results = searxng.search("hybrid search filetype:pdf", "ja", 5, http)

    assert tav_results == (
        WebResult(url="https://tav.example/1", title="Tav 1", snippet="Snippet 1"),
    )
    assert exa_results == (WebResult(url="https://exa.example/1", title="Exa 1", snippet="Hi 1"),)
    assert srx_results == (WebResult(url="https://srx.example/1", title="Srx 1", snippet="Body 1"),)
    assert http.post_calls[0][2]["Authorization"] == "Bearer tavily-secret-k"
    assert "language" not in http.post_calls[0][1]
    assert http.post_calls[1][2]["x-api-key"] == "exa-secret-k"
    assert "language" not in http.post_calls[1][1]
    assert http.get_calls[0][1]["language"] == "ja"
    assert http.get_calls[0][1]["format"] == "json"


@pytest.mark.parametrize("status_code", [402, 432, 433])
def test_http_backends_translate_quota_status_to_exhausted(status_code: int) -> None:
    http = StubHttp(
        {
            "https://api.tavily.com/search": ProviderHttpError(
                status_code, "https://api.tavily.com/search"
            ),
            "https://api.exa.ai/search": ProviderRateLimited("429"),
            "https://searx.local/search": ProviderHttpError(
                status_code, "https://searx.local/search"
            ),
        }
    )
    with pytest.raises(BackendQuotaExhausted) as tav_err:
        TavilyBackend("key-a").search("rag", "en", 5, http)
    assert tav_err.value.backend_name == "tavily"
    with pytest.raises(BackendQuotaExhausted) as exa_err:
        ExaBackend("key-b").search("rag", "en", 5, http)
    assert exa_err.value.backend_name == "exa"
    with pytest.raises(BackendQuotaExhausted) as srx_err:
        SearxngBackend("https://searx.local").search("rag", "en", 5, http)
    assert srx_err.value.backend_name == "searxng"


def test_ddgs_backend_maps_fields_regions_spacing_and_errors() -> None:
    clock = FakeClock()
    rows = (
        {"href": "https://ddg.example/a", "title": "Title A", "body": "Body A"},
        {"href": "https://ddg.example/b", "title": "Title B", "body": "Body B"},
    )
    stub = StubDdgsClient(rows)
    backend = DdgsBackend(clock=clock, min_interval_seconds=1.5, client=stub)
    http = StubHttp({})
    first = backend.search("rag", "ja", 5, http)
    second = backend.search("rag", "pt", 5, http)
    third = backend.search("rag", "yo", 5, http)
    assert first[0] == WebResult(url="https://ddg.example/a", title="Title A", snippet="Body A")
    assert len(second) == 2
    assert len(third) == 2
    assert [region for _, region, _ in stub.calls] == ["jp-jp", "br-pt", "wt-wt"]
    assert clock.monotonic() >= 3.0

    with pytest.raises(BackendQuotaExhausted):
        DdgsBackend(
            clock=clock,
            min_interval_seconds=0.0,
            client=StubDdgsClient(RatelimitException("limit")),
        ).search("q", "en", 5, http)
    with pytest.raises(ProviderTimeout):
        DdgsBackend(
            clock=clock,
            min_interval_seconds=0.0,
            client=StubDdgsClient(TimeoutException("slow")),
        ).search("q", "en", 5, http)
    with pytest.raises(ProviderResponseInvalid):
        DdgsBackend(
            clock=clock,
            min_interval_seconds=0.0,
            client=StubDdgsClient(DDGSException("err")),
        ).search("q", "en", 5, http)


def test_ddgs_backend_rejects_video_and_social_media_hosts() -> None:
    clock = FakeClock()
    blocked_urls = (
        "https://youtube.com/watch?v=1",
        "https://www.youtube.com/watch?v=2",
        "https://m.youtube.com/watch?v=3",
        "https://youtu.be/abc123",
        "https://vimeo.com/12345",
        "https://player.vimeo.com/video/12345",
        "https://tiktok.com/@user/video/1",
        "https://www.tiktok.com/@user/video/2",
        "https://instagram.com/p/abc",
        "https://facebook.com/post/1",
        "https://m.facebook.com/post/2",
        "https://x.com/user/status/1",
        "https://mobile.x.com/user/status/2",
        "https://twitter.com/user/status/3",
        "https://mobile.twitter.com/user/status/4",
    )
    allowed_urls = (
        "https://notyoutube.example/paper.pdf",
        "https://mybox.com/sea-pineapple.pdf",
        "https://en.wikipedia.org/wiki/Sea_pineapple",
    )
    rows = tuple(
        {"href": url, "title": f"Result {idx}", "body": "Snippet"}
        for idx, url in enumerate((*blocked_urls, *allowed_urls))
    )
    backend = DdgsBackend(clock=clock, min_interval_seconds=0.0, client=StubDdgsClient(rows))
    results = backend.search("sea pineapple", "en", 10, StubHttp({}))
    assert tuple(item.url for item in results) == allowed_urls


def test_ddgs_backend_rejects_malformed_serp_concatenation_rows() -> None:
    clock = FakeClock()
    long_glued = (
        "Sea Pineapple Overview "
        + ("A" * 110)
        + " | Marine Biology Guide "
        + ("B" * 110)
        + " - Coastal Farming"
    )
    long_monograph = "Aquaculture of Halocynthia roretzi in temperate coastal waters: " + (
        "word " * 40
    )
    rows = (
        {
            "href": "https://spam.example/1",
            "title": "Sea Pineapple ... Halocynthia roretzi ... Aquaculture",
            "body": "Glued snippet",
        },
        {
            "href": "https://spam.example/2",
            "title": "Sea Pineapple \u2026 Halocynthia roretzi \u2026 Farming",
            "body": "Unicode glued snippet",
        },
        {"href": "https://spam.example/3", "title": long_glued, "body": "Long glued"},
        {
            "href": "https://ok.example/1",
            "title": "Aquaculture of Sea Pineapple in Coastal Waters...",
            "body": "Normal truncated title",
        },
        {"href": "https://ok.example/2", "title": long_monograph, "body": "Legit monograph"},
    )
    backend = DdgsBackend(clock=clock, min_interval_seconds=0.0, client=StubDdgsClient(rows))
    results = backend.search("sea pineapple", "en", 10, StubHttp({}))
    assert tuple(item.url for item in results) == (
        "https://ok.example/1",
        "https://ok.example/2",
    )
