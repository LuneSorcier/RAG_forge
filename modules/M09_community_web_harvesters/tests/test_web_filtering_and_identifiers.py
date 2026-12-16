from collections.abc import Mapping
from pathlib import Path
from typing import override

from m02_runtime.api import open_runtime
from m02_runtime.contracts import JsonValue, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
    ProviderResponseInvalid,
)
from m09_community_web.api import (
    ExaBackend,
    FakeWebSearchBackend,
    SearxngBackend,
    TavilyBackend,
)
from m09_community_web.contracts import WebProviderSettings, WebResult
from m09_community_web.providers_web_search import WebSearchProvider, _result_to_candidate


class _MapHttp(PoliteHttpClient):
    def __init__(self, responses: Mapping[str, JsonValue]) -> None:
        self._responses = responses

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (params, headers, secret_params)
        return self._responses[url]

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
        self,
        url: str,
        body: Mapping[str, JsonValue],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (body, headers)
        return self._responses[url]

    @override
    def post_form(
        self,
        url: str,
        form: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (form, headers)
        raise ProviderResponseInvalid(url)


def _blocked_and_allowed_results() -> tuple[WebResult, ...]:
    urls = (
        "https://youtube.com/watch?v=1",
        "https://www.youtube.com/watch?v=2",
        "https://youtu.be/abc",
        "https://vimeo.com/123",
        "https://tiktok.com/@u/video/1",
        "https://instagram.com/p/1",
        "https://facebook.com/post/1",
        "https://x.com/user/status/1",
        "https://mobile.x.com/user/status/2",
        "https://twitter.com/user/status/3",
        "https://docs.example.org/paper.pdf",
        "https://mybox.com/guide",
    )
    return tuple(
        WebResult(url=url, title=f"Result {idx}", snippet="Body") for idx, url in enumerate(urls)
    )


def test_web_search_provider_filters_video_and_social_hosts_from_non_ddgs_backends(
    tmp_path: Path,
) -> None:
    backend = FakeWebSearchBackend(
        "tavily",
        supports_operators=False,
        default_results=_blocked_and_allowed_results(),
    )
    query = HarvestQuery(
        topic_slug="host-filter",
        language_queries=(
            LanguageQueries(
                language="en",
                academic_queries=(),
                book_queries=(),
                web_queries=("sea pineapple",),
            ),
        ),
        max_candidates_per_provider_language=20,
    )
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        provider = WebSearchProvider(
            context,
            backends=(backend,),
            settings=WebProviderSettings(document_query_variants=False, max_results_per_query=20),
        )
        batch = run_harvest(context, query, (provider,), _MapHttp({}))
    assert tuple(item.landing_url for item in batch.candidates) == (
        "https://docs.example.org/paper.pdf",
        "https://mybox.com/guide",
    )


def test_http_web_backends_filter_blocked_hosts_uniformly() -> None:
    entries: list[JsonValue] = [
        {
            "url": "https://youtube.com/watch?v=1",
            "title": "YT",
            "content": "Video",
            "text": "Video",
        },
        {"url": "https://x.com/u/status/1", "title": "X", "content": "Post", "text": "Post"},
        {"url": "https://docs.example.org/ok", "title": "Ok", "content": "Doc", "text": "Doc"},
    ]
    http = _MapHttp(
        {
            "https://api.tavily.com/search": {"results": entries},
            "https://api.exa.ai/search": {"results": entries},
            "https://searx.local/search": {"results": entries},
        }
    )
    assert [item.url for item in TavilyBackend("k").search("q", "en", 5, http)] == [
        "https://docs.example.org/ok"
    ]
    assert [item.url for item in ExaBackend("k").search("q", "en", 5, http)] == [
        "https://docs.example.org/ok"
    ]
    assert [
        item.url for item in SearxngBackend("https://searx.local").search("q", "en", 5, http)
    ] == ["https://docs.example.org/ok"]


def _web_result(url: str) -> WebResult:
    return WebResult(url=url, title="Title", snippet="Snippet")


def test_result_to_candidate_extracts_doi_from_resolver_and_publisher_urls() -> None:
    doi_cand = _result_to_candidate(
        _web_result("https://doi.org/10.1016/j.aqrep.2023.101606"), "en"
    )
    assert doi_cand.doi == "10.1016/j.aqrep.2023.101606"
    assert doi_cand.arxiv_id is None
    assert doi_cand.open_download_urls == ("https://doi.org/10.1016/j.aqrep.2023.101606",)

    dx_cand = _result_to_candidate(_web_result("http://dx.doi.org/10.1000/ABC?ref=1#s"), "en")
    assert dx_cand.doi == "10.1000/abc"

    wiley = _result_to_candidate(
        _web_result("https://onlinelibrary.wiley.com/doi/10.1111/are.15123"), "en"
    )
    assert wiley.doi == "10.1111/are.15123"

    acm = _result_to_candidate(
        _web_result("https://dl.acm.org/doi/pdf/10.1145/3580305.3599888?dl=1"), "en"
    )
    assert acm.doi == "10.1145/3580305.3599888"

    regular = _result_to_candidate(_web_result("https://example.org/guide"), "en")
    assert regular.doi is None
    assert regular.arxiv_id is None


def test_result_to_candidate_extracts_arxiv_id_and_prioritizes_pdf_url() -> None:
    abs_cand = _result_to_candidate(_web_result("https://arxiv.org/abs/2510.21831"), "en")
    assert abs_cand.arxiv_id == "2510.21831"
    assert abs_cand.doi is None
    assert abs_cand.open_download_urls == (
        "https://arxiv.org/pdf/2510.21831",
        "https://arxiv.org/abs/2510.21831",
    )

    versioned = _result_to_candidate(
        _web_result("https://arxiv.org/pdf/2510.21831v2.pdf?dl=1"), "en"
    )
    assert versioned.arxiv_id == "2510.21831"
    assert versioned.open_download_urls == (
        "https://arxiv.org/pdf/2510.21831",
        "https://arxiv.org/pdf/2510.21831v2.pdf?dl=1",
    )

    exact_pdf = _result_to_candidate(_web_result("https://arxiv.org/pdf/2510.21831"), "en")
    assert exact_pdf.arxiv_id == "2510.21831"
    assert exact_pdf.open_download_urls == ("https://arxiv.org/pdf/2510.21831",)

    legacy = _result_to_candidate(
        _web_result("https://export.arxiv.org/abs/hep-th/9901001v1"), "en"
    )
    assert legacy.arxiv_id == "hep-th/9901001"
    assert legacy.open_download_urls == (
        "https://arxiv.org/pdf/hep-th/9901001",
        "https://export.arxiv.org/abs/hep-th/9901001v1",
    )
