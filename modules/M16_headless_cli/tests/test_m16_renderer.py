from m02_runtime.contracts import CanonicalSourceId, RunId
from m15_pipeline.contracts import (
    BuildDefaults,
    BuildSummary,
    DoctorCheck,
    DoctorReport,
    HandoffDeferred,
    HandoffRequested,
    InspectResult,
    ListPacksResult,
    OperatorNotice,
    PackSummaryView,
    PipelineEvent,
    QueryHit,
    QueryResult,
    ReviewItem,
    ReviewPlanView,
    ReviewReady,
    RunFinished,
    SetupResult,
    SourceFinished,
    SourceStarted,
    SourceView,
    StageChanged,
    WarningRaised,
)
from m16_cli.renderer import format_event, render_result, single_line


def _base_envelope() -> dict[str, object]:
    return {"run_id": RunId("20261212T000000Z-cli-abcd"), "job_id": None, "staging_files_active": 0}


def test_format_stage_and_source_events_and_single_line() -> None:
    assert single_line("a\nb\rc") == "a b c"
    env = _base_envelope()
    events: list[PipelineEvent] = [
        StageChanged.model_validate({**env, "stage": "plan"}),
        SourceStarted.model_validate({**env, "number": 1, "total": 6, "title": "Paper\nOne"}),
        SourceFinished.model_validate(
            {**env, "number": 1, "title": "Paper One", "outcome": "rejected", "reason_code": "ERR"}
        ),
        WarningRaised.model_validate({**env, "message": "endpoint 404"}),
    ]
    rendered = [format_event(event) for event in events]
    assert all("\n" not in line and "\r" not in line for line in rendered)
    assert "source 1/6: Paper One" in rendered[1]
    assert "source 1: Paper One -> rejected (ERR)" in rendered[2]
    assert rendered[3] == "WARNING: endpoint 404"


def test_format_review_handoff_and_finished_events() -> None:
    env = _base_envelope()
    item = ReviewItem(
        number=1, title="Paper One", role="primary", included=True, semantic_score=0.9
    )
    notice = OperatorNotice(
        handoff_id="h1",
        title="Gated",
        page_url="http://127.0.0.1/sign-in",
        instruction="Sign in",
        timeout_seconds=60,
    )
    summary = BuildSummary(
        run_id=RunId("20261212T000000Z-cli-abcd"),
        job_id=None,
        topic_slug="demo-rag",
        status="completed",
        knowledge_pack_relpath="knowledge-bases/demo-rag",
        sources_planned=1,
        sources_committed=1,
        sources_rejected=0,
        sources_skipped_unavailable=0,
        sources_deferred_human=0,
        sources_failed=0,
        sources_skipped_already_committed=0,
        runtime_log_relpath="app-runtime-logs/log.jsonl",
    )
    events: list[PipelineEvent] = [
        ReviewReady.model_validate(
            {**env, "plan": ReviewPlanView(topic_slug="demo-rag", items=(item,))}
        ),
        HandoffRequested.model_validate({**env, "notice": notice}),
        HandoffDeferred.model_validate({**env, "title": "Gated"}),
        RunFinished.model_validate({**env, "summary": summary}),
    ]
    rendered = [format_event(event) for event in events]
    assert len(rendered) == 4
    assert all("\n" not in line and "\r" not in line for line in rendered)


def test_render_build_summary_and_review_plan() -> None:
    items = tuple(
        ReviewItem(
            number=idx,
            title=f"Source {idx}",
            role="reserve" if idx == 6 else "primary",
            included=True,
            semantic_score=0.8,
        )
        for idx in range(1, 7)
    )
    paused = BuildSummary(
        run_id=RunId("20261212T000000Z-cli-abcd"),
        job_id=None,
        topic_slug="demo-rag",
        status="paused_for_review",
        knowledge_pack_relpath="knowledge-bases/demo-rag",
        sources_planned=6,
        sources_committed=0,
        sources_rejected=0,
        sources_skipped_unavailable=0,
        sources_deferred_human=0,
        sources_failed=0,
        sources_skipped_already_committed=0,
        runtime_log_relpath="app-runtime-logs/log.jsonl",
    )
    lines, code = render_result(paused, ReviewPlanView(topic_slug="demo-rag", items=items))
    assert code == 0
    assert lines[-1] == "status: paused_for_review"
    assert any(line.startswith("6. [reserve] Source 6") for line in lines)

    failed = paused.model_copy(update={"status": "failed", "failure_message": "boom"})
    fail_lines, fail_code = render_result(failed)
    assert fail_code == 1
    assert "error: boom" in fail_lines
    assert fail_lines[-1] == "status: failed"


def test_render_query_inspect_list_doctor_setup_defaults() -> None:
    query_res = QueryResult(
        topic_slug="demo-rag",
        retrieval_mode="hybrid",
        hits=(
            QueryHit(
                number=1,
                title="Hybrid Paper",
                heading_path=("Intro",),
                page_start=3,
                score=0.91,
                snippet="hybrid search details",
            ),
            QueryHit(
                number=2,
                title="Web Note",
                heading_path=(),
                page_start=None,
                score=0.5,
                snippet="notes",
            ),
        ),
    )
    q_lines, q_code = render_result(query_res)
    assert q_code == 0
    assert "1. Hybrid Paper (page 3, score: 0.9100) - hybrid search details" in q_lines
    assert "2. Web Note (page n/a, score: 0.5000) - notes" in q_lines
    assert q_lines[-1] == "status: completed"


def test_render_inspect_and_list() -> None:
    pack = PackSummaryView(
        topic_slug="demo-rag",
        canonical_title="Demo RAG",
        source_count=1,
        chunk_count=2,
        embedding_model="e5",
        execution_mode="full_auto",
        sealed=True,
    )
    i_lines, i_code = render_result(
        InspectResult(
            summary=pack,
            sources=(
                SourceView(
                    canonical_id=CanonicalSourceId("doi:10.1/a"),
                    title="Doc",
                    outcome="committed",
                    chunk_count=2,
                ),
            ),
        )
    )
    assert i_code == 0
    assert i_lines[-1] == "status: completed"

    l_lines, l_code = render_result(ListPacksResult(packs=(pack,)))
    assert l_code == 0
    assert l_lines[-1] == "status: completed"


def test_render_doctor_setup_and_defaults() -> None:
    d_lines, d_code = render_result(
        DoctorReport(
            checks=(
                DoctorCheck(name="python_runtime", ok=True, detail="OK: Python 3.12"),
                DoctorCheck(name="ai_service", ok=False, detail="MISSING: start Ollama"),
            )
        )
    )
    assert d_code == 0
    assert "1. OK python_runtime: Python 3.12" in d_lines
    assert "2. MISSING ai_service: start Ollama" in d_lines

    s_lines, s_code = render_result(SetupResult(saved=False, ai_service_reachable=False))
    assert s_code == 1
    assert s_lines[-1] == "status: failed"

    bd_lines, bd_code = render_result(
        BuildDefaults(
            search_languages=("en",), depth_profile="standard", execution_mode="full_auto"
        )
    )
    assert bd_code == 0
    assert bd_lines[-1] == "status: completed"
