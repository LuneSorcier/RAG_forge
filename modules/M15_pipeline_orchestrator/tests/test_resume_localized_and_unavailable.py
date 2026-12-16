import math
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Literal, override

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, LanguageCode, RuntimeOpenRequest
from m04_embeddings.contracts import EmbeddingBatch, EmbeddingEngine
from m10_acquisition_planner.api import plan_to_json
from m10_acquisition_planner.contracts import AcquisitionPlan, DownloadLink, PlannedSourceItem
from m11_staging_guard.api import NoExtendedAccess
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    DestinationPolicy,
    ExtendedAccessPort,
    ExtendedFetchResult,
)
from m14_knowledge_store.api import open_pack_writer
from m14_knowledge_store.contracts import (
    ChunkInput,
    PackOpenRequest,
    SourceCommitRecord,
    SourceOutcomeRecord,
)
from m15_pipeline.acquisition import _should_process
from m15_pipeline.demo.pdf import build_text_pdf
from m15_pipeline.demo.server import DemoFile, demo_url, serve_demo_files
from m15_pipeline.events import EventEmitter
from m15_pipeline.resume_flow import PackJobRequest, PackRun, StoredPack, _run_pack
from m15_pipeline.services import AcquisitionServices

if TYPE_CHECKING:
    from m15_pipeline.contracts import PipelineEvent


class _TopicEngine(EmbeddingEngine):
    @property
    @override
    def model_id(self) -> str:
        return "resume-topic-engine"

    @property
    @override
    def dimensions(self) -> int:
        return 3

    @override
    def embed(self, texts: Sequence[str], kind: Literal["query", "passage"]) -> EmbeddingBatch:
        _ = kind
        vectors = tuple(
            (0.20, math.sqrt(1.0 - 0.20**2), 0.0) if "LOCAL_JA" in text else (1.0, 0.0, 0.0)
            for text in texts
        )
        return EmbeddingBatch(vectors=vectors, model_id=self.model_id, dimensions=self.dimensions)

    @override
    def relevance(self, cosine_similarity: float) -> float:
        return max(0.0, min(1.0, cosine_similarity))

    @override
    def count_tokens(self, text: str) -> int:
        return max(1, len(text.split()))


class _StubExtended(ExtendedAccessPort):
    def __init__(self, rescue_url: str) -> None:
        self._rescue_url = rescue_url
        self.calls: list[CanonicalSourceId] = []

    @override
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        self.calls.append(target.canonical_id)
        return ExtendedFetchResult(
            status="resolved_url", resolved_url=self._rescue_url, detail="stub resolved"
        )


def _planned_item(
    rank: int, canonical_id: str, url: str, language: LanguageCode = "en"
) -> PlannedSourceItem:
    return PlannedSourceItem(
        canonical_id=CanonicalSourceId(canonical_id),
        rank=rank,
        role="primary",
        included=True,
        source_kind="academic_paper",
        title=f"Source {rank}",
        authors=("Author",),
        publication_year=2025,
        doi=None,
        isbn=None,
        arxiv_id=None,
        license_label=None,
        download_links=(DownloadLink(url=url, channel="open_link"),) if url else (),
        discovered_by_providers=("openalex",),
        language=language,
        language_from_record=True,
        cosine_score=0.7,
        llm_score=0.9,
        semantic_score=0.8,
        relevance_rationale="relevant",
    )


def _make_run(
    slug: str,
    title: str,
    engine: EmbeddingEngine,
    extended: ExtendedAccessPort,
    port: int,
) -> PackRun:
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0", allowed_loopback_ports=(port,))
    return PackRun(
        request=PackJobRequest(slug, None, None),
        stored=StoredPack(title, "0" * 64, engine.model_id, "review_plan"),
        mode="review_plan",
        services=AcquisitionServices(engine=engine, extended=extended, policy=policy),
        rebind=lambda loaded: loaded,
    )


def _done_commit(port: int) -> SourceCommitRecord:
    chunk = ChunkInput(chunk_index=0, heading_path=(), page_start=1, page_end=1, text="Body")
    return SourceCommitRecord(
        canonical_id=CanonicalSourceId("url:done"),
        title="Source 1",
        authors=("Author",),
        publication_year=2025,
        doi=None,
        isbn=None,
        arxiv_id=None,
        license_label=None,
        source_kind="academic_paper",
        acquisition_channel="open_link",
        resolved_url=demo_url(port, "done.pdf"),
        sha256_hex="aa" * 32,
        byte_size=10,
        verdict_code="VALID_EMBEDDED_TEXT",
        language="en",
        linked_documents=(),
        full_markdown="# Done\n\nBody",
        chunks=(chunk,),
    )


def _outcome(
    cid: str, title: str, outcome: Literal["rejected", "skipped_unavailable"]
) -> SourceOutcomeRecord:
    return SourceOutcomeRecord(
        canonical_id=CanonicalSourceId(cid),
        title=title,
        authors=(),
        source_kind="academic_paper",
        outcome=outcome,
        reason_code=outcome,
        detail=outcome,
    )


def _seed_resume_pack(ctx: RuntimeContext, engine: EmbeddingEngine, port: int) -> AcquisitionPlan:
    items = (
        _planned_item(1, "url:done", demo_url(port, "done.pdf")),
        _planned_item(2, "url:bad", demo_url(port, "bad.pdf")),
        _planned_item(3, "url:unavail", ""),
    )
    plan = AcquisitionPlan(
        plan_version=1,
        topic_slug="resume-unavail-pack",
        canonical_title="Sea Pineapple",
        core_themes=("Halocynthia roretzi",),
        source_budget=3,
        reserve_budget=0,
        deduplicated_removed_count=0,
        ranking_mode="embedding_plus_llm",
        items=items,
    )
    req = PackOpenRequest(
        topic_slug=plan.topic_slug,
        canonical_title=plan.canonical_title,
        brief_hash="0" * 64,
        execution_mode="review_plan",
    )
    with open_pack_writer(ctx, req, engine) as writer:
        writer.save_plan_text(plan_to_json(plan))
        writer.commit_source(_done_commit(port))
        writer.record_outcome(_outcome("url:bad", "Source 2", "rejected"))
        writer.record_outcome(_outcome("url:unavail", "Source 3", "skipped_unavailable"))
    return plan


def test_should_process_matrix_for_deferred_and_unavailable() -> None:
    assert _should_process(None, retry_deferred=False, retry_unavailable=False) is True
    assert _should_process("committed", retry_deferred=True, retry_unavailable=True) is False
    assert _should_process("rejected", retry_deferred=True, retry_unavailable=True) is False
    assert _should_process("failed", retry_deferred=True, retry_unavailable=True) is False
    assert _should_process("deferred_human", retry_deferred=False, retry_unavailable=True) is False
    assert _should_process("deferred_human", retry_deferred=True, retry_unavailable=False) is True
    assert (
        _should_process("skipped_unavailable", retry_deferred=True, retry_unavailable=False)
        is False
    )
    assert (
        _should_process("skipped_unavailable", retry_deferred=False, retry_unavailable=True) is True
    )


def test_review_plan_confirm_preserves_localized_topic_queries(tmp_path: Path) -> None:
    ja_pdf = build_text_pdf(("LOCAL_JA " + " ".join(["word"] * 80),))
    files = {"ja.pdf": DemoFile(body=ja_pdf, content_type="application/pdf")}
    with (
        serve_demo_files(files) as port,
        open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx,
    ):
        engine = _TopicEngine()
        plan = AcquisitionPlan(
            plan_version=1,
            topic_slug="ja-review-pack",
            canonical_title="Sea Pineapple Aquaculture",
            core_themes=("Halocynthia roretzi",),
            source_budget=1,
            reserve_budget=0,
            deduplicated_removed_count=0,
            ranking_mode="embedding_plus_llm",
            items=(_planned_item(1, "url:ja-review", demo_url(port, "ja.pdf"), "ja"),),
            localized_topic_queries={"ja": "LOCAL_JA マボヤ 養殖"},
        )
        req = PackOpenRequest(
            topic_slug="ja-review-pack",
            canonical_title=plan.canonical_title,
            brief_hash="0" * 64,
            execution_mode="review_plan",
        )
        with open_pack_writer(ctx, req, engine) as writer:
            writer.save_plan_text(plan_to_json(plan))
        events: list[PipelineEvent] = []
        run = _make_run(plan.topic_slug, plan.canonical_title, engine, NoExtendedAccess(), port)
        summary = _run_pack(ctx, run, EventEmitter(ctx, events.append))
    assert (summary.status, summary.sources_committed, summary.sources_rejected) == (
        "completed",
        1,
        0,
    )


def test_resume_retries_skipped_unavailable_only_with_active_extended_access(
    tmp_path: Path,
) -> None:
    pdf_bytes = build_text_pdf(("Sea Pineapple Halocynthia roretzi " + " ".join(["word"] * 80),))
    files = {"rescued.pdf": DemoFile(body=pdf_bytes, content_type="application/pdf")}
    with (
        serve_demo_files(files) as port,
        open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx,
    ):
        engine = _TopicEngine()
        plan = _seed_resume_pack(ctx, engine, port)
        events: list[PipelineEvent] = []
        emitter = EventEmitter(ctx, events.append)
        no_ext_run = _make_run(
            plan.topic_slug, plan.canonical_title, engine, NoExtendedAccess(), port
        )
        first = _run_pack(ctx, no_ext_run, emitter)
        assert first.sources_committed == 0
        assert first.sources_rejected == 0

        stub_ext = _StubExtended(demo_url(port, "rescued.pdf"))
        ext_run = _make_run(plan.topic_slug, plan.canonical_title, engine, stub_ext, port)
        second = _run_pack(ctx, ext_run, emitter)
        assert second.status == "completed"
        assert second.sources_committed == 1
        assert second.sources_rejected == 0
        assert second.sources_skipped_already_committed == 1
        assert stub_ext.calls == [CanonicalSourceId("url:unavail")]
