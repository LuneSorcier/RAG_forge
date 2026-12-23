from dataclasses import dataclass

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import LogLevel, LogPayload
from m15_pipeline.contracts import (
    MODULE_ID,
    BuildSummary,
    EventEnvelope,
    EventSink,
    HandoffDeferred,
    HandoffRequested,
    OperatorNotice,
    PipelineEvent,
    PipelineStage,
    ReviewPlanView,
    ReviewReady,
    RunFinished,
    SourceFinished,
    SourceOutcome,
    SourceStarted,
    StageChanged,
    WarningRaised,
)


@dataclass(frozen=True)
class SourceReport:
    number: int
    title: str
    outcome: SourceOutcome
    reason_code: str | None = None


class EventEmitter:
    def __init__(self, context: RuntimeContext, sink: EventSink) -> None:
        self._context = context
        self._sink = sink

    def stage(self, stage: PipelineStage) -> None:
        event = self._build(StageChanged, stage=stage)
        self._send(event, {"stage": stage})

    def source_started(self, number: int, total: int, title: str) -> None:
        event = self._build(SourceStarted, number=number, total=total, title=title)
        self._send(event, {"number": number, "total": total, "title": title})

    def source_finished(self, report: SourceReport) -> None:
        event = self._build(
            SourceFinished,
            number=report.number,
            title=report.title,
            outcome=report.outcome,
            reason_code=report.reason_code,
        )
        payload: LogPayload = {
            "number": report.number,
            "title": report.title,
            "outcome": report.outcome,
            "reason_code": report.reason_code,
        }
        self._send(event, payload)

    def review_ready(self, plan: ReviewPlanView) -> None:
        event = self._build(ReviewReady, plan=plan)
        self._send(event, {"topic_slug": plan.topic_slug, "items": len(plan.items)})

    def handoff_requested(self, notice: OperatorNotice) -> None:
        event = self._build(HandoffRequested, notice=notice)
        self._send(event, {"handoff_id": notice.handoff_id, "title": notice.title})

    def handoff_deferred(self, title: str) -> None:
        self._send(self._build(HandoffDeferred, title=title), {"title": title})

    def warning(self, message: str) -> None:
        self._send(self._build(WarningRaised, message=message), {"message": message})

    def finished(self, summary: BuildSummary) -> None:
        payload: LogPayload = {
            "topic_slug": summary.topic_slug,
            "status": summary.status,
            "committed": summary.sources_committed,
            "rejected": summary.sources_rejected,
            "failed": summary.sources_failed,
            "failure_message": summary.failure_message,
            "ranking_mode": summary.ranking_mode,
            "provider_error_count": sum(
                1
                for diag in summary.provider_diagnostics
                if diag.status in {"error", "timeout", "rate_limited"}
            ),
        }
        self._send(self._build(RunFinished, summary=summary), payload)

    def staging_file_count(self) -> int:
        staging_dir = self._context.paths.staging_dir
        if not staging_dir.is_dir():
            return 0
        return sum(1 for entry in staging_dir.iterdir() if entry.is_file())

    def _build[E: EventEnvelope](self, kind: type[E], **fields: object) -> E:
        envelope = EventEnvelope(
            run_id=self._context.run_id,
            job_id=self._context.job_id,
            staging_files_active=self.staging_file_count(),
        )
        return kind.model_validate({**envelope.model_dump(), **fields})

    def _send(self, event: PipelineEvent, payload: LogPayload) -> None:
        level: LogLevel = "WARNING" if event.kind == "warning_raised" else "INFO"
        self._context.logger.event(MODULE_ID, level, event.kind, payload)
        self._sink(event)
