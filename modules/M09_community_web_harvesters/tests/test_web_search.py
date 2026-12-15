from collections.abc import Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import override

import pytest
from ddgs.exceptions import DDGSException

from m02_runtime.api import FakeClock, RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import JsonValue, LanguageCode, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
    ProviderHttpError,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m09_community_web.api import FakeWebSearchBackend
from m09_community_web.contracts import BackendQuotaExhausted, WebProviderSettings, WebResult
from m09_community_web.providers_web_search import WebSearchProvider, _plan_language_queries


class UnusedHttp(PoliteHttpClient):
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


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def _query(
    web: tuple[str, ...],
    academic: tuple[str, ...] = (),
    language: LanguageCode = "en",
    limit: int = 10,
) -> HarvestQuery:
    group = LanguageQueries(
        language=language, academic_queries=academic, book_queries=(), web_queries=web
    )
    return HarvestQuery(
        topic_slug="web-test",
        language_queries=(group,),
        max_candidates_per_provider_language=limit,
    )


def _chain_backends() -> tuple[FakeWebSearchBackend, FakeWebSearchBackend, FakeWebSearchBackend]:
    first = FakeWebSearchBackend(
        "tavily", supports_operators=False, responses={"q1": BackendQuotaExhausted("tavily")}
    )
    second = FakeWebSearchBackend(
        "exa",
        supports_operators=False,
        responses={
            "q1": (WebResult(url="https://exa.example/q1", title="Exa Q1", snippet="S1"),),
            "q2": ProviderTimeout("timed out"),
        },
    )
    third = FakeWebSearchBackend(
        "searxng",
        supports_operators=True,
        responses={
            "acad filetype:pdf": (
                WebResult(url="https://files.example/paper.pdf", title="PDF", snippet="Doc"),
            ),
            "q2": (WebResult(url="https://srx.example/q2", title="Srx Q2", snippet="S2"),),
        },
    )
    return (first, second, third)


def test_web_search_chain_quota_timeout_and_operators(context: RuntimeContext) -> None:
    first_backend, second_backend, third_backend = _chain_backends()
    provider = WebSearchProvider(
        context,
        backends=(first_backend, second_backend, third_backend),
        settings=WebProviderSettings(document_query_variants=True, max_results_per_query=10),
    )
    batch = run_harvest(
        context, _query(("q1", "q2"), academic=("acad",)), (provider,), UnusedHttp()
    )
    assert batch.provider_statuses[0].status == "ok"
    assert [call[0] for call in first_backend.calls] == ["q1"]
    assert [call[0] for call in second_backend.calls] == ["q1", "q2"]
    assert [call[0] for call in third_backend.calls] == ["acad filetype:pdf", "q2"]
    urls = {item.landing_url for item in batch.candidates}
    assert urls == {
        "https://files.example/paper.pdf",
        "https://exa.example/q1",
        "https://srx.example/q2",
    }
    assert all(
        item.source_kind == "web_page" and item.open_download_urls == (item.landing_url,)
        for item in batch.candidates
    )


@pytest.mark.parametrize("status_code", [401, 403])
def test_web_search_key_rejected_skips_backend_and_logs(
    context: RuntimeContext, status_code: int
) -> None:
    rejected = FakeWebSearchBackend(
        "tavily",
        supports_operators=False,
        responses={"q1": ProviderHttpError(status_code, "https://api.tavily.com/search")},
    )
    healthy = FakeWebSearchBackend(
        "exa",
        supports_operators=False,
        default_results=(WebResult(url="https://exa.example/ok", title="Ok", snippet="Ok"),),
    )
    provider = WebSearchProvider(
        context,
        backends=(rejected, healthy),
        settings=WebProviderSettings(document_query_variants=False),
    )
    batch = run_harvest(context, _query(("q1", "q2")), (provider,), UnusedHttp())
    assert batch.provider_statuses[0].status == "ok"
    assert len(rejected.calls) == 1
    assert len(healthy.calls) == 2
    log_text = context.logger.log_file.read_text(encoding="utf-8")
    assert '"backend_key_rejected"' in log_text


def test_web_search_all_exhausted_and_unconfigured(context: RuntimeContext) -> None:
    exhausted_one = FakeWebSearchBackend(
        "tavily", responses={"q1": BackendQuotaExhausted("tavily")}
    )
    exhausted_two = FakeWebSearchBackend("exa", responses={"q1": BackendQuotaExhausted("exa")})
    exhausted_provider = WebSearchProvider(
        context,
        backends=(exhausted_one, exhausted_two),
        settings=WebProviderSettings(document_query_variants=False),
    )
    rate_batch = run_harvest(context, _query(("q1",)), (exhausted_provider,), UnusedHttp())
    assert rate_batch.provider_statuses[0].status == "rate_limited"

    write_section(context, "providers.web", WebProviderSettings(backends=()))
    empty_provider = WebSearchProvider(context, backends=())
    skip_batch = run_harvest(context, _query(("q1",)), (empty_provider,), UnusedHttp())
    assert skip_batch.provider_statuses[0].status == "skipped_unconfigured"


def test_timeout_and_ddgs_error_only_skip_current_query(context: RuntimeContext) -> None:
    clock = FakeClock()
    clocked = replace(context, clock=clock)
    flaky = FakeWebSearchBackend(
        "tavily",
        responses={
            "q1": ProviderTimeout("slow"),
            "q2": DDGSException("transient"),
            "q3": (WebResult(url="https://tav.example/q3", title="Q3", snippet="Fast"),),
        },
    )
    backup = FakeWebSearchBackend(
        "exa",
        responses={
            "q1": (WebResult(url="https://exa.example/q1", title="Q1", snippet="Backup 1"),),
            "q2": (WebResult(url="https://exa.example/q2", title="Q2", snippet="Backup 2"),),
        },
    )
    provider = WebSearchProvider(
        clocked,
        backends=(flaky, backup),
        settings=WebProviderSettings(document_query_variants=False),
    )
    batch = run_harvest(clocked, _query(("q1", "q2", "q3")), (provider,), UnusedHttp())
    assert batch.provider_statuses[0].status == "ok"
    assert [call[0] for call in flaky.calls] == ["q1", "q2", "q3"]
    assert [call[0] for call in backup.calls] == ["q1", "q2"]
    assert len(batch.candidates) == 3


def test_plan_language_queries_preserves_quoted_phrases_and_deduplicates() -> None:
    quoted_group = LanguageQueries(
        language="en",
        academic_queries=('Aquaculture and Farming of "Sea Pineapple"',),
        book_queries=(),
        web_queries=(
            'Aquaculture and Farming of "Sea Pineapple" filetype:pdf',
            '  "Sea Pineapple"  aquaculture ',
            '"sea pineapple" aquaculture',
        ),
    )
    planned = _plan_language_queries(quoted_group, document_variants=True)
    assert [(item.text, item.requires_operators) for item in planned] == [
        ('Aquaculture and Farming of "Sea Pineapple" filetype:pdf', True),
        ('"Sea Pineapple" aquaculture', False),
    ]

    second_quoted = LanguageQueries(
        language="en",
        academic_queries=("sea pineapple review", '"Sea Pineapple" aquaculture'),
        book_queries=(),
        web_queries=(),
    )
    assert _plan_language_queries(second_quoted, document_variants=True)[0].text == (
        '"Sea Pineapple" aquaculture filetype:pdf'
    )

    inherited_quote = LanguageQueries(
        language="en",
        academic_queries=("aquaculture of sea pineapple",),
        book_queries=(),
        web_queries=('"Sea Pineapple" farming',),
    )
    assert _plan_language_queries(inherited_quote, document_variants=True)[0].text == (
        'aquaculture of "sea pineapple" filetype:pdf'
    )


def test_web_search_dispatches_quoted_pdf_query_without_duplicates(
    context: RuntimeContext,
) -> None:
    backend = FakeWebSearchBackend("searxng", supports_operators=True)
    provider = WebSearchProvider(
        context,
        backends=(backend,),
        settings=WebProviderSettings(document_query_variants=True, max_results_per_query=10),
    )
    group = LanguageQueries(
        language="en",
        academic_queries=('Aquaculture and Farming of "Sea Pineapple"',),
        book_queries=(),
        web_queries=(
            'Aquaculture and Farming of "Sea Pineapple" filetype:pdf',
            '  "Sea Pineapple"  guide ',
            '"sea pineapple" guide',
        ),
    )
    query = HarvestQuery(
        topic_slug="sea-pineapple",
        language_queries=(group,),
        max_candidates_per_provider_language=10,
    )
    batch = run_harvest(context, query, (provider,), UnusedHttp())
    assert batch.provider_statuses[0].status == "ok"
    assert [call[0] for call in backend.calls] == [
        'Aquaculture and Farming of "Sea Pineapple" filetype:pdf',
        '"Sea Pineapple" guide',
    ]
