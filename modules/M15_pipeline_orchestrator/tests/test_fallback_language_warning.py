import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from http import HTTPStatus
from pathlib import Path
from typing import override
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
from wsgiref.types import StartResponse, WSGIEnvironment

from m02_runtime.api import open_runtime
from m02_runtime.contracts import LanguageCode, RuntimeOpenRequest, SourceKind
from m03_llm_gateway.api import FakeLlmGateway
from m04_embeddings.api import FakeEmbeddingEngine
from m05_query_planner.contracts import SemanticResearchBrief
from m06_harvest_core.api import build_http_client
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    FixtureMode,
    HarvestProvider,
    HarvestQuery,
    OpenAccessLocator,
    PoliteHttpClient,
)
from m10_acquisition_planner.contracts import AcquisitionPlan
from m11_staging_guard.api import NoExtendedAccess
from m11_staging_guard.contracts import DestinationPolicy
from m15_pipeline.build_flow import BuildJob, BuildRequest, _plan_and_acquire, _topic_settings
from m15_pipeline.contracts import BuildSettings, BuildSummary, PipelineEvent, WarningRaised
from m15_pipeline.demo.content import HYBRID_PAGE
from m15_pipeline.demo.pdf import build_text_pdf
from m15_pipeline.events import EventEmitter
from m15_pipeline.services import AcquisitionServices, PlanningServices


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args: object, **kwargs: object) -> None:
        _ = (args, kwargs)


@contextmanager
def _pdf_server(pdf_bytes: bytes) -> Iterator[str]:
    def _app(environ: WSGIEnvironment, start_response: StartResponse) -> Iterable[bytes]:
        _ = environ
        headers = [("Content-Type", "application/pdf"), ("Content-Length", str(len(pdf_bytes)))]
        start_response(f"{HTTPStatus.OK.value} {HTTPStatus.OK.phrase}", headers)
        return [pdf_bytes]

    server: WSGIServer = make_server("127.0.0.1", 0, _app, handler_class=_QuietHandler)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    try:
        yield f"http://127.0.0.1:{int(server.server_address[1])}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


class _SingleProvider(HarvestProvider):
    def __init__(self, pdf_url: str) -> None:
        self._pdf_url = pdf_url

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
    def search(self, query: HarvestQuery, http: object) -> tuple[DiscoveredCandidate, ...]:
        _ = (query, http)
        return (
            DiscoveredCandidate(
                provider_name="openalex",
                provider_priority_rank=1,
                source_kind="academic_paper",
                title="Offline Hybrid RAG",
                authors=("A. Researcher",),
                publication_year=2025,
                doi="10.1000/rag1",
                isbn=None,
                arxiv_id=None,
                landing_url=self._pdf_url,
                open_download_urls=(self._pdf_url,),
                abstract_or_snippet=HYBRID_PAGE,
                license_label="cc-by",
                language="en",
                language_from_record=True,
            ),
        )


class _NoLocator(OpenAccessLocator):
    @override
    def locate(self, doi: str, http: PoliteHttpClient) -> tuple[str, ...]:
        _ = (doi, http)
        return ()


def _run_fallback_build(
    tmp_path: Path,
    base: str,
    slug: str,
    languages: tuple[LanguageCode, ...],
) -> tuple[BuildSummary, list[PipelineEvent]]:
    events: list[PipelineEvent] = []
    tmp_path.mkdir(parents=True, exist_ok=True)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        port = int(base.rsplit(":", 1)[1])
        policy = DestinationPolicy(user_agent="RAG-Forge/1.0", allowed_loopback_ports=(port,))
        engine = FakeEmbeddingEngine()
        planning = PlanningServices(
            llm=FakeLlmGateway(reachable=False),
            engine=engine,
            providers=(_SingleProvider(f"{base}/paper.pdf"),),
            locator=_NoLocator(),
            http=build_http_client(ctx, FixtureMode(kind="replay", directory=tmp_path)),
        )
        acquisition = AcquisitionServices(engine=engine, extended=NoExtendedAccess(), policy=policy)
        req = BuildRequest(
            topic_slug=slug,
            prompt="Offline Hybrid RAG",
            depth_profile="quick",
            execution_mode="full_auto",
            search_languages=languages,
            demo_variant=None,
            settings=BuildSettings(),
        )
        summary = _plan_and_acquire(
            ctx, BuildJob(req, planning, acquisition, EventEmitter(ctx, events.append))
        )
    return summary, events


def test_deterministic_fallback_uses_canonical_title_and_emits_language_warning(
    tmp_path: Path,
) -> None:
    with _pdf_server(build_text_pdf((HYBRID_PAGE,))) as base:
        summary_multi, events_multi = _run_fallback_build(
            tmp_path / "multi", base, "rag-multi", ("en", "ja", "pt")
        )
        assert summary_multi.status == "completed"
        warnings = [e.message for e in events_multi if isinstance(e, WarningRaised)]
        assert any("unavailable" in msg.lower() and "language" in msg.lower() for msg in warnings)
        assert events_multi[-1].staging_files_active == 0

        summary_single, events_single = _run_fallback_build(
            tmp_path / "single", base, "rag-single", ("en",)
        )
        assert summary_single.status == "completed"
        single_warnings = [e.message for e in events_single if isinstance(e, WarningRaised)]
        assert not any("language" in msg.lower() for msg in single_warnings)
        assert any("embedding_only" in msg for msg in single_warnings)
        assert events_single[-1].staging_files_active == 0


def test_topic_settings_uses_canonical_title_and_fallback_threshold() -> None:
    brief = SemanticResearchBrief(
        topic_slug="sea-pineapple",
        canonical_title="Aquaculture and Farming of Sea Pineapple",
        subject_domain="marine biology",
        prompt_language="en",
        core_themes=("sea pineapple", "aquaculture"),
        sub_questions=(),
        query_sets=(),
        inclusion_criteria=(),
        exclusion_criteria=(),
        source_budget=5,
        reserve_budget=2,
        brief_hash="0" * 64,
        planning_mode="deterministic_fallback",
    )
    plan = AcquisitionPlan(
        plan_version=1,
        topic_slug="sea-pineapple",
        canonical_title=brief.canonical_title,
        core_themes=brief.core_themes,
        source_budget=5,
        reserve_budget=2,
        deduplicated_removed_count=0,
        ranking_mode="embedding_only",
        items=(),
    )
    settings = BuildSettings()
    assert _topic_settings(brief, plan, settings) == (brief.canonical_title, 0.50)
    llm_brief = brief.model_copy(update={"planning_mode": "llm"})
    assert _topic_settings(llm_brief, plan, settings) == (
        f"{plan.canonical_title}\nsea pineapple\naquaculture",
        0.30,
    )
