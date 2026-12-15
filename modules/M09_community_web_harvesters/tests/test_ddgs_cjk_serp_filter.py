from collections.abc import Mapping
from typing import override

from m02_runtime.api import FakeClock
from m02_runtime.contracts import JsonValue
from m06_harvest_core.contracts import PoliteHttpClient, ProviderResponseInvalid
from m09_community_web.api import DdgsBackend
from m09_community_web.backends_ddgs import DdgsClient


class _StubHttp(PoliteHttpClient):
    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        raise ProviderResponseInvalid(url)

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        raise ProviderResponseInvalid(url)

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


class _StubDdgsClient(DdgsClient):
    def __init__(self, rows: tuple[Mapping[str, str], ...]) -> None:
        self._rows = rows

    @override
    def text(self, query: str, region: str, max_results: int) -> tuple[Mapping[str, str], ...]:
        _ = (query, region, max_results)
        return self._rows


def test_ddgs_rejects_cjk_glued_serp_titles_and_repeated_bracket_tags() -> None:
    clock = FakeClock()
    source7_title = (
        "[보고서]멍게 물렁증 원인체 특성 및 양식방법 개선 연구"
        "KR20120109423A - 멍게의 양식방법 - Google Patents"
        "멍게 - 위키백과, 우리 모두의 백과사전"
        "[보고서]멍게 물렁증원인체 특성 및 양식방법 개선 연구"
    )
    rows = (
        {"href": "https://spam.example/s7", "title": source7_title, "body": "Report"},
        {
            "href": "https://spam.example/pat",
            "title": "KR20120109423A - Google Patents멍게 양식",
            "body": "Glued patent",
        },
        {
            "href": "https://spam.example/ja",
            "title": "マボヤ - ウィキペディアマボヤ養殖技術",
            "body": "Glued ja wiki",
        },
        {
            "href": "https://spam.example/en",
            "title": "Sea pineapple - WikipediaAquaculture guide",
            "body": "Glued en wiki",
        },
        {
            "href": "https://spam.example/multi",
            "title": "멍게 - 위키백과, 우리 모두의 백과사전 멍게 양식 - Google Patents",
            "body": "Multi marker",
        },
        {
            "href": "https://spam.example/tag",
            "title": "[보고서]멍게 물렁증 원인체 연구 [보고서]해양 수산 보고서",
            "body": "Repeated tag",
        },
    )
    backend = DdgsBackend(clock=clock, min_interval_seconds=0.0, client=_StubDdgsClient(rows))
    assert backend.search("sea pineapple", "ko", 10, _StubHttp()) == ()


def test_ddgs_keeps_legitimate_single_result_cjk_and_site_titles() -> None:
    clock = FakeClock()
    allowed = (
        ("https://ok.example/1", "[보고서] 멍게 물렁증 원인체 특성 및 양식방법 개선 연구"),
        ("https://ok.example/2", "KR20120109423A - 멍게의 양식방법 - Google Patents"),
        ("https://ok.example/3", "멍게 - 위키백과, 우리 모두의 백과사전"),
        ("https://ok.example/4", "マボヤ - ウィキペディア"),
        ("https://ok.example/5", "Sea pineapple - Wikipedia"),
        ("https://ok.example/6", "Wikipedia's role in marine taxonomy"),
    )
    rows = tuple({"href": url, "title": title, "body": "Valid"} for url, title in allowed)
    backend = DdgsBackend(clock=clock, min_interval_seconds=0.0, client=_StubDdgsClient(rows))
    results = backend.search("sea pineapple", "ko", 10, _StubHttp())
    assert tuple(item.url for item in results) == tuple(url for url, _ in allowed)
