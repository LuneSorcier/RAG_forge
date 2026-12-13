from m15_pipeline.contracts import (
    BuildDefaults,
    BuildSummary,
    DoctorCheck,
    DoctorReport,
    HandoffDeferred,
    HandoffRequested,
    InspectResult,
    ListPacksResult,
    PipelineEvent,
    PipelineResult,
    QueryResult,
    ReviewPlanView,
    ReviewReady,
    RunFinished,
    SetupResult,
    SourceFinished,
    SourceStarted,
    StageChanged,
    WarningRaised,
)
from m16_cli.contracts import ExitCode


def single_line(text: str) -> str:
    return " ".join(text.replace("\r", " ").replace("\n", " ").split())


def _format_source_event(event: SourceStarted | SourceFinished) -> str:
    if isinstance(event, SourceStarted):
        return f"source {event.number}/{event.total}: {single_line(event.title)}"
    reason = f" ({single_line(event.reason_code)})" if event.reason_code else ""
    return f"source {event.number}: {single_line(event.title)} -> {event.outcome}{reason}"


def _format_handoff_or_review(
    event: ReviewReady | HandoffRequested | HandoffDeferred | RunFinished,
) -> str:
    if isinstance(event, ReviewReady):
        return f"review_ready: {event.plan.topic_slug} ({len(event.plan.items)} sources)"
    if isinstance(event, HandoffRequested):
        return f"handoff_requested: {single_line(event.notice.title)}"
    if isinstance(event, HandoffDeferred):
        return f"handoff_deferred: {single_line(event.title)}"
    return f"run_finished: {event.summary.topic_slug} ({event.summary.status})"


def format_event(event: PipelineEvent) -> str:
    if isinstance(event, WarningRaised):
        return f"WARNING: {single_line(event.message)}"
    if isinstance(event, StageChanged):
        return f"stage: {event.stage} (staging={event.staging_files_active})"
    if isinstance(event, (SourceStarted, SourceFinished)):
        return _format_source_event(event)
    return _format_handoff_or_review(event)


def _render_build_summary(
    summary: BuildSummary,
    review_plan: ReviewPlanView | None,
) -> tuple[tuple[str, ...], ExitCode]:
    lines: list[str] = [f"topic_slug: {summary.topic_slug}"]
    if summary.status == "paused_for_review" and review_plan is not None:
        lines.extend(
            f"{item.number}. [{item.role}] {single_line(item.title)} "
            f"(score={item.semantic_score:.4f})"
            for item in review_plan.items
        )
    else:
        lines.extend(
            [
                f"1. sources_planned: {summary.sources_planned}",
                f"2. sources_committed: {summary.sources_committed}",
                f"3. sources_rejected: {summary.sources_rejected}",
                f"4. sources_skipped_unavailable: {summary.sources_skipped_unavailable}",
                f"5. sources_deferred_human: {summary.sources_deferred_human}",
                f"6. sources_failed: {summary.sources_failed}",
                f"7. sources_skipped_already_committed: "
                f"{summary.sources_skipped_already_committed}",
            ]
        )
    if summary.failure_message:
        lines.append(f"error: {single_line(summary.failure_message)}")
    lines.append(f"status: {summary.status}")
    exit_code: ExitCode = 0 if summary.status in {"completed", "paused_for_review"} else 1
    return (tuple(lines), exit_code)


def _render_query_result(result: QueryResult) -> tuple[tuple[str, ...], ExitCode]:
    lines = [f"query: {result.topic_slug} ({result.retrieval_mode})"]
    for hit in result.hits:
        page_label = f"page {hit.page_start}" if hit.page_start is not None else "page n/a"
        lines.append(
            f"{hit.number}. {single_line(hit.title)} ({page_label}, score: {hit.score:.4f}) - "
            f"{single_line(hit.snippet)}"
        )
    lines.append("status: completed")
    return (tuple(lines), 0)


def _render_inspect_result(result: InspectResult) -> tuple[tuple[str, ...], ExitCode]:
    summary = result.summary
    lines = [
        f"pack: {summary.topic_slug} ({summary.source_count} sources, {summary.chunk_count} chunks)"
    ]
    for index, source in enumerate(result.sources, start=1):
        lines.append(
            f"{index}. {single_line(source.title)} [{source.outcome}, {source.chunk_count} chunks]"
        )
    lines.append("status: completed")
    return (tuple(lines), 0)


def _render_list_packs(result: ListPacksResult) -> tuple[tuple[str, ...], ExitCode]:
    lines = [f"packs: {len(result.packs)}"]
    for index, pack in enumerate(result.packs, start=1):
        lines.append(
            f"{index}. {pack.topic_slug} ({pack.source_count} sources, {pack.chunk_count} chunks)"
        )
    lines.append("status: completed")
    return (tuple(lines), 0)


def _format_doctor_check(index: int, check: DoctorCheck) -> str:
    tag = "OK" if check.ok else "MISSING"
    detail = single_line(check.detail)
    prefix = f"{tag}: "
    cleaned = detail[len(prefix) :] if detail.startswith(prefix) else detail
    return f"{index}. {tag} {check.name}: {cleaned}"


def _render_doctor_report(result: DoctorReport) -> tuple[tuple[str, ...], ExitCode]:
    lines = [
        _format_doctor_check(index, check) for index, check in enumerate(result.checks, start=1)
    ]
    lines.append("status: completed")
    return (tuple(lines), 0)


def _render_setup_result(result: SetupResult) -> tuple[tuple[str, ...], ExitCode]:
    status = "completed" if result.saved else "failed"
    lines = (
        f"1. saved: {result.saved}",
        f"2. ai_service_reachable: {result.ai_service_reachable}",
        f"status: {status}",
    )
    return (lines, 0 if result.saved else 1)


def _render_build_defaults(result: BuildDefaults) -> tuple[tuple[str, ...], ExitCode]:
    lines = (
        f"1. depth_profile: {result.depth_profile}",
        f"2. execution_mode: {result.execution_mode}",
        f"3. search_languages: {','.join(result.search_languages)}",
        "status: completed",
    )
    return (lines, 0)


def _render_non_build_result(
    result: QueryResult
    | InspectResult
    | ListPacksResult
    | DoctorReport
    | SetupResult
    | BuildDefaults,
) -> tuple[tuple[str, ...], ExitCode]:
    rendered: tuple[tuple[str, ...], ExitCode]
    if isinstance(result, QueryResult):
        rendered = _render_query_result(result)
    elif isinstance(result, InspectResult):
        rendered = _render_inspect_result(result)
    elif isinstance(result, ListPacksResult):
        rendered = _render_list_packs(result)
    elif isinstance(result, DoctorReport):
        rendered = _render_doctor_report(result)
    elif isinstance(result, SetupResult):
        rendered = _render_setup_result(result)
    else:
        rendered = _render_build_defaults(result)
    return rendered


def render_result(
    result: PipelineResult,
    review_plan: ReviewPlanView | None = None,
) -> tuple[tuple[str, ...], ExitCode]:
    if isinstance(result, BuildSummary):
        return _render_build_summary(result, review_plan)
    return _render_non_build_result(result)
