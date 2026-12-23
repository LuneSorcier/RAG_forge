from pathlib import Path
from typing import override

from m02_runtime.api import open_runtime
from m02_runtime.contracts import CanonicalSourceId, LanguageCode, RuntimeOpenRequest, SourceKind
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
    ProviderTimeout,
)
from m10_acquisition_planner.api import plan_to_json
from m10_acquisition_planner.contracts import AcquisitionPlan, DownloadLink, PlannedSourceItem
from m11_staging_guard.api import NoExtendedAccess
from m11_staging_guard.contracts import DestinationPolicy
from m14_knowledge_store.api import open_pack_writer
from m14_knowledge_store.contracts import PackOpenRequest
from m15_pipeline.build_flow import BuildJob, BuildRequest, _plan_and_acquire
from m15_pipeline.contracts import BuildSettings, PipelineEvent, WarningRaised
from m15_pipeline.demo.content import HYBRID_PAGE
from m15_pipeline.demo.pdf import build_text_pdf
from m15_pipeline.demo.server import DemoFile, demo_url, serve_demo_files
from m15_pipeline.events import EventEmitter
from m15_pipeline.resume_flow import PackJobRequest, PackRun, StoredPack, _run_pack
from m15_pipeline.services import AcquisitionServices, PlanningServices


class _OffTopicProvider(HarvestProvider):
    @property
    @override
    def name(self) -> str:
        return "openalex"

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
        return (
            DiscoveredCandidate(
                provider_name="openalex",
                provider_priority_rank=1,
                source_kind="academic_paper",
                title="Slow Cooked Tomato Sauce Recipe",
                authors=("Chef",),
                publication_year=2025,
                doi="10.1/cook",
                isbn=None,
                arxiv_id=None,
                landing_url="https://example.org/cook.pdf",
                open_download_urls=("https://example.org/cook.pdf",),
                abstract_or_snippet="Garlic basil olive oil pasta dinner recipe.",
                license_label="cc-by",
                language="en",
                language_from_record=True,
            ),
        )


class _TimeoutProvider(HarvestProvider):
    @property
    @override
    def name(self) -> str:
        return "doaj"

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
        detail = "timed out"
        raise ProviderTimeout(detail)


class _NoLocator(OpenAccessLocator):
    @override
    def locate(self, doi: str, http: PoliteHttpClient) -> tuple[str, ...]:
        _ = (doi, http)
        return ()


def test_filtered_zero_plan_with_degraded_ranking_preserves_embedding_only(tmp_path: Path) -> None:
    events: list[PipelineEvent] = []
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        engine = FakeEmbeddingEngine()
        planning = PlanningServices(
            llm=FakeLlmGateway(reachable=False),
            engine=engine,
            providers=(_OffTopicProvider(), _TimeoutProvider()),
            locator=_NoLocator(),
            http=build_http_client(ctx, FixtureMode(kind="replay", directory=tmp_path)),
        )
        policy = DestinationPolicy(user_agent="RAG-Forge/1.0")
        acquisition = AcquisitionServices(engine=engine, extended=NoExtendedAccess(), policy=policy)
        request = BuildRequest(
            topic_slug="zero-filtered",
            prompt="Offline Hybrid RAG",
            depth_profile="quick",
            execution_mode="full_auto",
            search_languages=("en",),
            demo_variant=None,
            settings=BuildSettings(),
        )
        summary = _plan_and_acquire(
            ctx, BuildJob(request, planning, acquisition, EventEmitter(ctx, events.append))
        )
    assert summary.status == "failed"
    assert summary.ranking_mode == "embedding_only"
    assert [
        (d.provider_name, d.status, d.candidate_count) for d in summary.provider_diagnostics
    ] == [
        ("openalex", "ok", 1),
        ("doaj", "timeout", 0),
    ]
    warnings = [event.message for event in events if isinstance(event, WarningRaised)]
    assert any("embedding_only" in msg for msg in warnings)
    assert any("doaj" in msg and "timeout" in msg for msg in warnings)


def _degraded_plan(url: str) -> AcquisitionPlan:
    item = PlannedSourceItem(
        canonical_id=CanonicalSourceId("doi:10.1/resume-deg"),
        rank=1,
        role="primary",
        included=True,
        source_kind="academic_paper",
        title="Offline Hybrid RAG",
        authors=("A. Researcher",),
        publication_year=2025,
        doi="10.1/resume-deg",
        isbn=None,
        arxiv_id=None,
        license_label="cc-by",
        download_links=(DownloadLink(url=url, channel="open_link"),),
        discovered_by_providers=("openalex",),
        language="en",
        language_from_record=True,
        cosine_score=0.9,
        llm_score=None,
        semantic_score=0.9,
        relevance_rationale="embedding score",
    )
    return AcquisitionPlan(
        plan_version=1,
        topic_slug="resume-degraded",
        canonical_title="Offline Hybrid RAG",
        core_themes=("hybrid search",),
        source_budget=1,
        reserve_budget=0,
        deduplicated_removed_count=0,
        ranking_mode="embedding_only",
        items=(item,),
    )


def test_resume_degraded_plan_emits_ranking_warning_and_sets_summary_mode(tmp_path: Path) -> None:
    pdf_bytes = build_text_pdf((HYBRID_PAGE,))
    files = {"paper.pdf": DemoFile(body=pdf_bytes, content_type="application/pdf")}
    events: list[PipelineEvent] = []
    with (
        serve_demo_files(files) as port,
        open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx,
    ):
        engine = FakeEmbeddingEngine()
        plan = _degraded_plan(demo_url(port, "paper.pdf"))
        pack_req = PackOpenRequest(
            topic_slug=plan.topic_slug,
            canonical_title=plan.canonical_title,
            brief_hash="0" * 64,
            execution_mode="review_plan",
        )
        with open_pack_writer(ctx, pack_req, engine) as writer:
            writer.save_plan_text(plan_to_json(plan))
        policy = DestinationPolicy(user_agent="RAG-Forge/1.0", allowed_loopback_ports=(port,))
        pack_run = PackRun(
            request=PackJobRequest(plan.topic_slug, None, None),
            stored=StoredPack(plan.canonical_title, "0" * 64, engine.model_id, "review_plan"),
            mode="review_plan",
            services=AcquisitionServices(engine=engine, extended=NoExtendedAccess(), policy=policy),
            rebind=lambda loaded: loaded,
        )
        summary = _run_pack(ctx, pack_run, EventEmitter(ctx, events.append))
        assert not any(ctx.paths.staging_dir.rglob("*"))
    assert summary.status == "completed"
    assert summary.ranking_mode == "embedding_only"
    warnings = [event.message for event in events if isinstance(event, WarningRaised)]
    assert any("embedding_only" in msg for msg in warnings)
    assert max(event.staging_files_active for event in events) <= 1
    assert events[-1].staging_files_active == 0
