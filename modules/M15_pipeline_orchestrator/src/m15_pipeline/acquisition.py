from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import Cancelled, LanguageCode
from m10_acquisition_planner.contracts import AcquisitionPlan, PlannedSourceItem
from m11_staging_guard.api import limits_from_settings, open_staging_guard
from m11_staging_guard.contracts import BuildFolderBusy, StagingDeleteFailed, StagingGuard
from m14_knowledge_store.contracts import PackSourceOutcome, PackWriter
from m15_pipeline.contracts import MODULE_ID, BuildSettings, BuildStatus, BuildSummary
from m15_pipeline.diagnostics import BuildDiagnostics
from m15_pipeline.events import EventEmitter
from m15_pipeline.services import AcquisitionServices
from m15_pipeline.source_runner import SourceRunner, SourceRunSetup
from m15_pipeline.summary import RunTally, build_summary, finish_run
from m15_pipeline.topic_check import topic_query_text


@dataclass(frozen=True)
class AcquisitionJob:
    plan: AcquisitionPlan
    writer: PackWriter
    services: AcquisitionServices
    emitter: EventEmitter
    settings: BuildSettings
    retry_deferred: bool
    topic_query: str | None = None
    min_topic_similarity: float | None = None
    localized_topic_queries: Mapping[LanguageCode, str] = MappingProxyType({})
    retry_unavailable: bool = False
    diagnostics: BuildDiagnostics | None = None


def _included_items(plan: AcquisitionPlan) -> tuple[PlannedSourceItem, ...]:
    return tuple(item for item in plan.items if item.included)


def _should_process(
    previous: PackSourceOutcome | None,
    *,
    retry_deferred: bool,
    retry_unavailable: bool = False,
) -> bool:
    if previous is None:
        return True
    if previous == "deferred_human":
        return retry_deferred
    if previous == "skipped_unavailable":
        return retry_unavailable
    return False


def _runner_for(context: RuntimeContext, job: AcquisitionJob, guard: StagingGuard) -> SourceRunner:
    return SourceRunner(
        SourceRunSetup(
            context=context,
            guard=guard,
            writer=job.writer,
            engine=job.services.engine,
            emitter=job.emitter,
            settings=job.settings,
            topic_query=(
                job.topic_query
                if job.topic_query is not None
                else topic_query_text(job.plan.canonical_title, job.plan.core_themes)
            ),
            min_topic_similarity=job.min_topic_similarity,
            localized_topic_queries=job.localized_topic_queries,
        )
    )


def _process_items(
    context: RuntimeContext, job: AcquisitionJob, guard: StagingGuard, tally: RunTally
) -> None:
    plan = job.plan
    committed = job.writer.committed_ids()
    recorded = {entry.canonical_id: entry.outcome for entry in job.writer.recorded_outcomes()}
    included = _included_items(plan)
    runner = _runner_for(context, job, guard)
    committed_count = sum(1 for item in plan.items if item.canonical_id in committed)
    prior_failed = any(outcome == "failed" for outcome in recorded.values())
    tally.prior_failed = prior_failed
    for item in included:
        context.cancel.raise_if_cancelled()
        if committed_count >= plan.source_budget:
            break
        if item.canonical_id in committed:
            tally.skipped_already_committed += 1
            continue
        previous = recorded.get(item.canonical_id)
        if not _should_process(
            previous,
            retry_deferred=job.retry_deferred,
            retry_unavailable=job.retry_unavailable,
        ):
            continue
        report = runner.run(item, len(included))
        tally.add(report)
        committed_count += 1 if report.outcome == "committed" else 0
        context.cancel.raise_if_cancelled()


def _end_of_build(context: RuntimeContext, job: AcquisitionJob, tally: RunTally) -> BuildSummary:
    job.writer.seal()
    for title in tally.deferred_titles:
        job.emitter.handoff_deferred(title)
    status: BuildStatus = (
        "partial_with_errors" if tally.failed or tally.prior_failed else "completed"
    )
    summary = build_summary(context, job.plan.topic_slug, status, tally)
    return finish_run(job.emitter, summary)


def run_acquisition(context: RuntimeContext, job: AcquisitionJob) -> BuildSummary:
    diagnostics = (
        job.diagnostics
        if job.diagnostics is not None
        else BuildDiagnostics(ranking_mode=job.plan.ranking_mode)
    )
    tally = RunTally(planned=len(_included_items(job.plan)), diagnostics=diagnostics)
    services = job.services
    limits = limits_from_settings(context)
    slug = job.plan.topic_slug
    try:
        with open_staging_guard(context, limits, services.policy, services.extended) as guard:
            _process_items(context, job, guard, tally)
    except Cancelled:
        context.logger.event(MODULE_ID, "WARNING", "build_cancelled", {"topic_slug": slug})
        return finish_run(job.emitter, build_summary(context, slug, "cancelled", tally))
    except (BuildFolderBusy, StagingDeleteFailed) as error:
        failure = build_summary(context, slug, "failed", tally, str(error))
        return finish_run(job.emitter, failure)
    return _end_of_build(context, job, tally)
