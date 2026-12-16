import math
import threading
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from http import HTTPStatus
from pathlib import Path
from typing import Literal, override
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
from wsgiref.types import StartResponse, WSGIEnvironment

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, LanguageCode, RuntimeOpenRequest
from m04_embeddings.contracts import EmbeddingBatch, EmbeddingEngine
from m05_query_planner.contracts import LocalizedQuerySet, SemanticResearchBrief
from m10_acquisition_planner.contracts import DownloadLink, PlannedSourceItem
from m11_staging_guard.api import NoExtendedAccess, open_staging_guard
from m11_staging_guard.contracts import (
    DestinationPolicy,
    DownloadLimits,
    StagingGuard,
)
from m14_knowledge_store.api import open_pack_writer
from m14_knowledge_store.contracts import PackOpenRequest, PackWriter
from m15_pipeline.build_flow import _localized_queries
from m15_pipeline.contracts import BuildSettings, PipelineEvent
from m15_pipeline.demo.pdf import build_text_pdf
from m15_pipeline.events import EventEmitter
from m15_pipeline.source_runner import SourceRunner, SourceRunSetup
from m15_pipeline.topic_check import OFF_TOPIC_CODE, localized_topic_queries


class _ControlledEngine(EmbeddingEngine):
    @property
    @override
    def model_id(self) -> str:
        return "controlled-test-engine"

    @property
    @override
    def dimensions(self) -> int:
        return 3

    @override
    def embed(self, texts: Sequence[str], kind: Literal["query", "passage"]) -> EmbeddingBatch:
        _ = kind
        return EmbeddingBatch(
            vectors=tuple(self._vec(text) for text in texts),
            model_id=self.model_id,
            dimensions=self.dimensions,
        )

    def _vec(self, text: str) -> tuple[float, float, float]:
        if "LOCAL_JA" in text or "LOCAL_KO" in text:
            return (0.27, math.sqrt(1.0 - 0.27**2), 0.0)
        if "SPECIALIZED_EN" in text:
            return (0.38, 0.0, math.sqrt(1.0 - 0.38**2))
        if "OFF_TOPIC_COOKING" in text:
            return (0.05, 0.0, math.sqrt(1.0 - 0.05**2))
        return (1.0, 0.0, 0.0)

    @override
    def relevance(self, cosine_similarity: float) -> float:
        return max(0.0, min(1.0, cosine_similarity))

    @override
    def count_tokens(self, text: str) -> int:
        return max(1, len(text.split()))


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args: object, **kwargs: object) -> None:
        _ = (args, kwargs)


@contextmanager
def _serve_routes(routes: dict[str, tuple[HTTPStatus, str, bytes]]) -> Iterator[str]:
    def _app(environ: WSGIEnvironment, start_response: StartResponse) -> Iterable[bytes]:
        path = str(environ.get("PATH_INFO", "/"))
        status, ctype, payload = routes.get(path, (HTTPStatus.NOT_FOUND, "text/plain", b"404"))
        headers = [("Content-Type", ctype), ("Content-Length", str(len(payload)))]
        start_response(f"{status.value} {status.phrase}", headers)
        return [payload]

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


def _item(
    canonical_id: str,
    url: str,
    language: LanguageCode,
    llm_score: float | None,
) -> PlannedSourceItem:
    return PlannedSourceItem(
        canonical_id=CanonicalSourceId(canonical_id),
        rank=1,
        role="primary",
        included=True,
        source_kind="academic_paper",
        title="Test Source",
        authors=("Author",),
        publication_year=2025,
        doi=None,
        isbn=None,
        arxiv_id=None,
        license_label=None,
        download_links=(DownloadLink(url=url, channel="open_link"),),
        discovered_by_providers=("openalex",),
        language=language,
        language_from_record=True,
        cosine_score=0.6,
        llm_score=llm_score,
        semantic_score=0.7,
        relevance_rationale="test",
    )


def _build_setup(
    ctx: RuntimeContext,
    guard: StagingGuard,
    writer: PackWriter,
    emitter: EventEmitter,
    *,
    localized: dict[LanguageCode, str] | None,
    min_topic_similarity: float | None,
) -> SourceRunSetup:
    return SourceRunSetup(
        context=ctx,
        guard=guard,
        writer=writer,
        engine=_ControlledEngine(),
        emitter=emitter,
        settings=BuildSettings(),
        topic_query="EN_TOPIC Sea Pineapple Aquaculture",
        min_topic_similarity=min_topic_similarity,
        localized_topic_queries=localized or {},
    )


def _loc_pack_req() -> PackOpenRequest:
    return PackOpenRequest(
        topic_slug="loc-test",
        canonical_title="Sea Pineapple",
        brief_hash="0" * 64,
        execution_mode="full_auto",
    )


def _run_one(
    tmp_path: Path,
    routes: dict[str, tuple[HTTPStatus, str, bytes]],
    item: PlannedSourceItem,
    *,
    localized: dict[LanguageCode, str] | None = None,
    min_topic_similarity: float | None = None,
) -> tuple[str, str | None, list[PipelineEvent]]:
    events: list[PipelineEvent] = []
    tmp_path.mkdir(parents=True, exist_ok=True)
    with (
        _serve_routes(routes) as base,
        open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx,
    ):
        port = int(base.rsplit(":", 1)[1])
        limits = DownloadLimits(max_bytes=1048576, timeout_seconds=5.0, max_attempts=1)
        policy = DestinationPolicy(user_agent="RAG-Forge/1.0", allowed_loopback_ports=(port,))
        links = tuple(
            DownloadLink(url=f"{base}{lnk.url}", channel=lnk.channel) for lnk in item.download_links
        )
        with (
            open_staging_guard(ctx, limits, policy, NoExtendedAccess()) as guard,
            open_pack_writer(ctx, _loc_pack_req(), _ControlledEngine()) as writer,
        ):
            setup = _build_setup(
                ctx,
                guard,
                writer,
                EventEmitter(ctx, events.append),
                localized=localized,
                min_topic_similarity=min_topic_similarity,
            )
            report = SourceRunner(setup).run(item.model_copy(update={"download_links": links}), 1)
        assert not any(ctx.paths.staging_dir.rglob("*"))
    return report.outcome, report.reason_code, events


def test_localized_topic_query_accepts_japanese_and_korean_docs(tmp_path: Path) -> None:
    ja_qs = LocalizedQuerySet(
        language="ja",
        academic_queries=("LOCAL_JA マボヤ 養殖",),
        book_queries=("マボヤ",),
        web_queries=("LOCAL_JA ホヤ 養殖",),
    )
    ko_qs = LocalizedQuerySet(
        language="ko",
        academic_queries=("LOCAL_KO 멍게 양식",),
        book_queries=("멍게",),
        web_queries=("LOCAL_KO 우렁쉥이",),
    )
    loc_map = dict(localized_topic_queries((ja_qs, ko_qs)))
    assert "LOCAL_JA マボヤ 養殖" in loc_map["ja"]
    assert "LOCAL_KO 멍게 양식" in loc_map["ko"]
    ja_pdf = build_text_pdf(("LOCAL_JA " + " ".join(["word"] * 80),))
    ko_pdf = build_text_pdf(("LOCAL_KO " + " ".join(["word"] * 80),))
    ja_out, _, _ = _run_one(
        tmp_path / "ja",
        {"/ja.pdf": (HTTPStatus.OK, "application/pdf", ja_pdf)},
        _item("url:ja1", "/ja.pdf", "ja", 0.9),
        localized=loc_map,
    )
    ko_out, _, _ = _run_one(
        tmp_path / "ko",
        {"/ko.pdf": (HTTPStatus.OK, "application/pdf", ko_pdf)},
        _item("url:ko1", "/ko.pdf", "ko", 0.9),
        localized=loc_map,
    )
    assert ja_out == "committed"
    assert ko_out == "committed"


def test_localized_queries_disabled_in_deterministic_fallback() -> None:
    ja_qs = LocalizedQuerySet(
        language="ja",
        academic_queries=("LOCAL_JA マボヤ",),
        book_queries=("マボヤ",),
        web_queries=("LOCAL_JA ホヤ",),
    )
    brief = SemanticResearchBrief(
        topic_slug="sea-pineapple",
        canonical_title="Sea Pineapple Aquaculture",
        subject_domain="marine biology",
        prompt_language="en",
        core_themes=("sea pineapple",),
        sub_questions=(),
        query_sets=(ja_qs,),
        inclusion_criteria=(),
        exclusion_criteria=(),
        source_budget=5,
        reserve_budget=2,
        brief_hash="0" * 64,
        planning_mode="llm",
    )
    assert dict(_localized_queries(brief)) == dict(localized_topic_queries((ja_qs,)))
    assert (
        dict(
            _localized_queries(brief.model_copy(update={"planning_mode": "deterministic_fallback"}))
        )
        == {}
    )


def test_calibrated_thresholds_for_llm_vetted_vs_fallback_sources(tmp_path: Path) -> None:
    pdf_bytes = build_text_pdf(("SPECIALIZED_EN " + " ".join(["word"] * 80),))
    routes = {"/spec.pdf": (HTTPStatus.OK, "application/pdf", pdf_bytes)}

    llm_outcome, _, _ = _run_one(
        tmp_path / "llm",
        routes,
        _item("url:spec-llm", "/spec.pdf", "en", 0.9),
    )
    assert llm_outcome == "committed"

    unvetted_outcome, unvetted_reason, _ = _run_one(
        tmp_path / "unvetted",
        routes,
        _item("url:spec-none", "/spec.pdf", "en", None),
    )
    assert unvetted_outcome == "rejected"
    assert unvetted_reason == OFF_TOPIC_CODE

    fallback_outcome, fallback_reason, _ = _run_one(
        tmp_path / "fallback",
        routes,
        _item("url:spec-fb", "/spec.pdf", "en", 0.9),
        min_topic_similarity=0.50,
    )
    assert fallback_outcome == "rejected"
    assert fallback_reason == OFF_TOPIC_CODE
