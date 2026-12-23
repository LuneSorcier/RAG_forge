import json
from pathlib import Path
from typing import override

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import LanguageCode, RuntimeOpenRequest, SourceKind
from m03_llm_gateway.api import FakeLlmGateway
from m04_embeddings.api import FakeEmbeddingEngine
from m06_harvest_core.api import build_http_client
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    FixtureMode,
    HarvestProvider,
    HarvestQuery,
    OpenAccessLocator,
    PoliteHttpClient,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m10_acquisition_planner.contracts import RankingSettings
from m11_staging_guard.api import NoExtendedAccess
from m11_staging_guard.contracts import DestinationPolicy
from m15_pipeline.build_flow import BuildJob, BuildRequest, _plan_and_acquire
from m15_pipeline.contracts import BuildSettings, BuildSummary, PipelineEvent, WarningRaised
from m15_pipeline.demo.answers import brief_draft_answer, score_batch_answers
from m15_pipeline.demo.content import HYBRID_PAGE
from m15_pipeline.demo.pdf import build_text_pdf
from m15_pipeline.demo.server import DemoFile, demo_url, serve_demo_files
from m15_pipeline.events import EventEmitter
from m15_pipeline.services import AcquisitionServices, PlanningServices

TEST_SECRET_KEY: str = "sk-M15-DIAG-SECRET-987654"


class _StaticProvider(HarvestProvider):
    def __init__(self, provider_name: str, candidates: tuple[DiscoveredCandidate, ...]) -> None:
        self._name = provider_name
        self.candidates = candidates

    @property
    @override
    def name(self) -> str:
        return self._name

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper",)

    @property
    @override
    def priority_rank(self) -> int:
        return 1

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        _ = (query, http)
        return self.candidates


class _FailingProvider(HarvestProvider):
    def __init__(self, provider_name: str, error: Exception) -> None:
        self._name = provider_name
        self._error = error

    @property
    @override
    def name(self) -> str:
        return self._name

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper",)

    @property
    @override
    def priority_rank(self) -> int:
        return 2

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        _ = (query, http)
        raise self._error


class _EmptyLocator(OpenAccessLocator):
    @override
    def locate(self, doi: str, http: PoliteHttpClient) -> tuple[str, ...]:
        _ = (doi, http)
        return ()


def _candidate(url: str, title: str, doi: str) -> DiscoveredCandidate:
    return DiscoveredCandidate(
        provider_name="openalex",
        provider_priority_rank=1,
        source_kind="academic_paper",
        title=title,
        authors=("A. Researcher",),
        publication_year=2025,
        doi=doi,
        isbn=None,
        arxiv_id=None,
        landing_url=url,
        open_download_urls=(url,),
        abstract_or_snippet=HYBRID_PAGE,
        license_label="cc-by",
        language="en",
        language_from_record=True,
    )


def _rebind_providers(
    providers: tuple[HarvestProvider, ...], port: int
) -> tuple[HarvestProvider, ...]:
    rebound: list[HarvestProvider] = []
    for prov in providers:
        if not isinstance(prov, _StaticProvider):
            rebound.append(prov)
            continue
        items = tuple(
            item.model_copy(
                update={
                    "landing_url": demo_url(port, item.landing_url),
                    "open_download_urls": tuple(
                        demo_url(port, link) for link in item.open_download_urls
                    ),
                }
            )
            for item in prov.candidates
        )
        rebound.append(_StaticProvider(prov.name, items))
    return tuple(rebound)


def _make_job(
    ctx: RuntimeContext,
    providers: tuple[HarvestProvider, ...],
    llm: FakeLlmGateway,
    port: int,
    *,
    events: list[PipelineEvent],
    execution_mode: str,
) -> BuildJob:
    engine = FakeEmbeddingEngine()
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0", allowed_loopback_ports=(port,))
    planning = PlanningServices(
        llm=llm,
        engine=engine,
        providers=_rebind_providers(providers, port),
        locator=_EmptyLocator(),
        http=build_http_client(ctx, FixtureMode(kind="replay", directory=ctx.paths.repo_root)),
    )
    acquisition = AcquisitionServices(engine=engine, extended=NoExtendedAccess(), policy=policy)
    req = BuildRequest(
        topic_slug="diag-topic",
        prompt="Offline Hybrid RAG",
        depth_profile="quick",
        execution_mode="review_plan" if execution_mode == "review_plan" else "full_auto",
        search_languages=("en",),
        demo_variant=None,
        settings=BuildSettings(),
    )
    return BuildJob(req, planning, acquisition, EventEmitter(ctx, events.append))


def _run_custom_build(
    tmp_path: Path,
    providers: tuple[HarvestProvider, ...],
    llm: FakeLlmGateway,
    *,
    execution_mode: str = "full_auto",
    llm_batch_size: int = 20,
) -> tuple[BuildSummary, list[PipelineEvent], str]:
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "secrets.env").write_text(
        f"RAG_FORGE_LLM_API_KEY={TEST_SECRET_KEY}\n", encoding="utf-8"
    )
    pdf_bytes = build_text_pdf((HYBRID_PAGE,))
    files = {
        "first.pdf": DemoFile(body=pdf_bytes, content_type="application/pdf"),
        "second.pdf": DemoFile(body=pdf_bytes, content_type="application/pdf"),
    }
    events: list[PipelineEvent] = []
    with (
        serve_demo_files(files) as port,
        open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx,
    ):
        write_section(ctx, "ranking", RankingSettings(llm_batch_size=llm_batch_size))
        job = _make_job(ctx, providers, llm, port, events=events, execution_mode=execution_mode)
        summary = _plan_and_acquire(ctx, job)
        log_text = ctx.logger.log_file.read_text(encoding="utf-8")
        assert not any(ctx.paths.staging_dir.rglob("*"))
    return summary, events, log_text


def test_healthy_build_populates_diagnostics_without_warnings(tmp_path: Path) -> None:
    providers: tuple[HarvestProvider, ...] = (
        _StaticProvider("openalex", (_candidate("first.pdf", "Offline Hybrid RAG", "10.1/a"),)),
        _FailingProvider("core", ProviderNotConfigured("no api key")),
    )
    llm = FakeLlmGateway((brief_draft_answer(), *score_batch_answers(1, 20)))
    summary, events, _ = _run_custom_build(tmp_path, providers, llm)
    assert summary.status == "completed"
    assert summary.ranking_mode == "embedding_plus_llm"
    assert [
        (item.provider_name, item.status, item.candidate_count)
        for item in summary.provider_diagnostics
    ] == [("openalex", "ok", 1), ("core", "skipped_unconfigured", 0)]
    assert not [event for event in events if isinstance(event, WarningRaised)]
    assert max(event.staging_files_active for event in events) <= 1
    assert events[-1].staging_files_active == 0


def test_degraded_embedding_only_and_failing_providers_emit_warnings(tmp_path: Path) -> None:
    providers: tuple[HarvestProvider, ...] = (
        _StaticProvider("openalex", (_candidate("first.pdf", "Offline Hybrid RAG", "10.1/a"),)),
        _FailingProvider("wikipedia", ProviderResponseInvalid(f"bad payload {TEST_SECRET_KEY}")),
        _FailingProvider("semantic_scholar", ProviderRateLimited("429 limit")),
        _FailingProvider("doaj", ProviderTimeout("request timed out")),
        _FailingProvider("core", ProviderNotConfigured("missing key")),
    )
    summary, events, log_text = _run_custom_build(
        tmp_path, providers, FakeLlmGateway(reachable=False)
    )
    assert summary.ranking_mode == "embedding_only"
    assert {item.provider_name: item.status for item in summary.provider_diagnostics} == {
        "openalex": "ok",
        "wikipedia": "error",
        "semantic_scholar": "rate_limited",
        "doaj": "timeout",
        "core": "skipped_unconfigured",
    }
    assert TEST_SECRET_KEY not in summary.model_dump_json()
    warnings = [event.message for event in events if isinstance(event, WarningRaised)]
    assert all(TEST_SECRET_KEY not in msg for msg in warnings)
    assert any("embedding_only" in msg for msg in warnings)
    assert any("wikipedia" in msg and "error" in msg for msg in warnings)
    assert any("semantic_scholar" in msg and "rate_limited" in msg for msg in warnings)
    assert any("doaj" in msg and "timeout" in msg for msg in warnings)
    assert not any("core" in msg or "openalex" in msg for msg in warnings)
    records = [json.loads(line) for line in log_text.splitlines()]
    assert any(rec["event"] == "ranking_mode_degraded" for rec in records)
    assert any(rec["event"] == "provider_harvest_degraded" for rec in records)
    assert TEST_SECRET_KEY not in log_text
    assert max(event.staging_files_active for event in events) <= 1
    assert events[-1].staging_files_active == 0


def test_hybrid_partial_and_review_pause_surface_diagnostics(tmp_path: Path) -> None:
    candidates = (
        _candidate("first.pdf", "Offline Hybrid RAG Part One", "10.1/p1"),
        _candidate("second.pdf", "Offline Hybrid RAG Part Two", "10.1/p2"),
    )
    providers: tuple[HarvestProvider, ...] = (_StaticProvider("openalex", candidates),)
    llm = FakeLlmGateway((brief_draft_answer(), score_batch_answers(1, 1)[0]))
    summary, events, _ = _run_custom_build(
        tmp_path, providers, llm, execution_mode="review_plan", llm_batch_size=1
    )
    assert summary.status == "paused_for_review"
    assert summary.ranking_mode == "hybrid_partial"
    assert len(summary.provider_diagnostics) == 1
    assert summary.provider_diagnostics[0].candidate_count == 2
    assert any("hybrid_partial" in e.message for e in events if isinstance(e, WarningRaised))


def test_zero_plan_failure_preserves_provider_diagnostics(tmp_path: Path) -> None:
    providers: tuple[HarvestProvider, ...] = (
        _FailingProvider("wikipedia", ProviderResponseInvalid("query error")),
    )
    summary, events, _ = _run_custom_build(tmp_path, providers, FakeLlmGateway(reachable=False))
    assert summary.status == "failed"
    assert summary.ranking_mode is None
    assert [(d.provider_name, d.status) for d in summary.provider_diagnostics] == [
        ("wikipedia", "error")
    ]
    assert any("wikipedia" in e.message for e in events if isinstance(e, WarningRaised))
    assert not any(
        "embedding_plus_llm" in e.message for e in events if isinstance(e, WarningRaised)
    )
