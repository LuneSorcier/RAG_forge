from pathlib import Path

from m02_runtime.api import RuntimeContext
from m15_pipeline.contracts import BuildStatus, BuildSummary, ProviderDiagnostic
from m15_pipeline.diagnostics import BuildDiagnostics
from m15_pipeline.events import EventEmitter, SourceReport


class RunTally:
    def __init__(
        self,
        planned: int = 0,
        diagnostics: BuildDiagnostics | None = None,
    ) -> None:
        self.planned = planned
        self.committed = 0
        self.rejected = 0
        self.skipped_unavailable = 0
        self.deferred_human = 0
        self.failed = 0
        self.prior_failed = False
        self.skipped_already_committed = 0
        self.deferred_titles: list[str] = []
        self.ranking_mode: str | None = None if diagnostics is None else diagnostics.ranking_mode
        self.provider_diagnostics: tuple[ProviderDiagnostic, ...] = (
            () if diagnostics is None else diagnostics.provider_diagnostics
        )

    def add(self, report: SourceReport) -> None:
        if report.outcome == "committed":
            self.committed += 1
        elif report.outcome == "rejected":
            self.rejected += 1
        elif report.outcome == "skipped_unavailable":
            self.skipped_unavailable += 1
        elif report.outcome == "deferred_human":
            self.deferred_human += 1
            self.deferred_titles.append(report.title)
        else:
            self.failed += 1


def _relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def build_summary(
    context: RuntimeContext,
    topic_slug: str,
    status: BuildStatus,
    tally: RunTally,
    failure_message: str | None = None,
) -> BuildSummary:
    paths = context.paths
    return BuildSummary(
        run_id=context.run_id,
        job_id=context.job_id,
        topic_slug=topic_slug,
        status=status,
        knowledge_pack_relpath=_relative(paths.knowledge_bases_dir / topic_slug, paths.repo_root),
        sources_planned=tally.planned,
        sources_committed=tally.committed,
        sources_rejected=tally.rejected,
        sources_skipped_unavailable=tally.skipped_unavailable,
        sources_deferred_human=tally.deferred_human,
        sources_failed=tally.failed,
        sources_skipped_already_committed=tally.skipped_already_committed,
        failure_message=failure_message,
        runtime_log_relpath=_relative(context.logger.log_file, paths.repo_root),
        ranking_mode=tally.ranking_mode,
        provider_diagnostics=tally.provider_diagnostics,
    )


def finish_run(emitter: EventEmitter, summary: BuildSummary) -> BuildSummary:
    emitter.stage("finish")
    emitter.finished(summary)
    return summary
