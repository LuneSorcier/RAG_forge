import queue
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from types import MappingProxyType

from m02_runtime.api import RuntimeContext
from m15_pipeline.api import run_command
from m15_pipeline.contracts import (
    BuildCommand,
    BuildStatus,
    BuildSummary,
    ConfirmPlanCommand,
    OperatorPrompt,
    PipelineEvent,
    PipelineResult,
    ResumeCommand,
    RunFinished,
    WarningRaised,
)
from m17_web_ui.contracts import (
    IMPORT_BUSY_MESSAGE,
    MODULE_ID,
    JobStatus,
    WebBuildJobResponse,
    WebUiError,
)
from m17_web_ui.handoffs import HandoffBroker, WebOperatorPrompt

type WebJobCommand = BuildCommand | ResumeCommand | ConfirmPlanCommand

STATUS_FROM_SUMMARY: MappingProxyType[BuildStatus, JobStatus] = MappingProxyType(
    {
        "completed": "completed",
        "partial_with_errors": "completed",
        "paused_for_review": "paused_for_review",
        "cancelled": "cancelled",
        "failed": "failed",
    }
)
ACTIVE_STATUSES: frozenset[JobStatus] = frozenset({"running", "awaiting_handoff"})


@dataclass(frozen=True)
class StreamEnd:
    status: JobStatus


type StreamItem = PipelineEvent | StreamEnd


class BuildJob:
    def __init__(self, context: RuntimeContext, topic_slug: str) -> None:
        self.context = context
        self.topic_slug = topic_slug
        self.stream: queue.Queue[StreamItem] = queue.Queue()
        self._lock = threading.Lock()
        self._status: JobStatus = "running"
        self._confirmed = False

    @property
    def job_id(self) -> str:
        return self.context.job_id or ""

    @property
    def status(self) -> JobStatus:
        with self._lock:
            return self._status

    def awaiting_confirmation(self) -> bool:
        with self._lock:
            return self._status == "paused_for_review" and not self._confirmed

    def mark_confirmed(self) -> None:
        with self._lock:
            self._confirmed = True

    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    def wait_started(self) -> None:
        self._move_active("awaiting_handoff")

    def wait_ended(self) -> None:
        self._move_active("running")

    def _move_active(self, status: JobStatus) -> None:
        with self._lock:
            if self._status in ACTIVE_STATUSES:
                self._status = status

    def emit(self, event: PipelineEvent) -> None:
        self.stream.put(event)

    def finish(self, status: JobStatus) -> None:
        with self._lock:
            self._status = status
        self.stream.put(StreamEnd(status))

    def response(self) -> WebBuildJobResponse:
        return WebBuildJobResponse(
            job_id=self.job_id,
            topic_slug=self.topic_slug,
            events_url=f"/api/builds/{self.job_id}/events",
            status=self.status,
        )


def _status_of(result: PipelineResult) -> JobStatus:
    if isinstance(result, BuildSummary):
        return STATUS_FROM_SUMMARY[result.status]
    return "failed"


def _failed_summary(job: BuildJob, error: Exception) -> BuildSummary:
    return BuildSummary(
        run_id=job.context.run_id,
        job_id=job.job_id,
        topic_slug=job.topic_slug,
        status="failed",
        knowledge_pack_relpath="",
        sources_planned=0,
        sources_committed=0,
        sources_rejected=0,
        sources_skipped_unavailable=0,
        sources_deferred_human=0,
        sources_failed=0,
        sources_skipped_already_committed=0,
        failure_message=f"The build stopped with an error ({type(error).__name__})",
        runtime_log_relpath=job.context.logger.log_file.name,
    )


class JobRegistry:
    def __init__(self, context: RuntimeContext, broker: HandoffBroker) -> None:
        self._context = context
        self.broker = broker
        self._lock = threading.Lock()
        self._jobs: dict[str, BuildJob] = {}
        self._importing: bool = False

    def start(self, command: WebJobCommand, topic_slug: str) -> BuildJob:
        with self._lock:
            job = self._register(topic_slug)
        return self._spawn(job, command)

    @contextmanager
    def hold_import(self) -> Iterator[None]:
        with self._lock:
            self._refuse_when_busy()
            self._importing = True
        try:
            yield
        finally:
            with self._lock:
                self._importing = False

    def _refuse_when_busy(self) -> None:
        if self._importing:
            raise WebUiError.busy(IMPORT_BUSY_MESSAGE)
        if any(existing.is_active() for existing in self._jobs.values()):
            raise WebUiError.busy()

    def _register(self, topic_slug: str) -> BuildJob:
        self._refuse_when_busy()
        job = BuildJob(self._context.for_job("build"), topic_slug)
        self._jobs[job.job_id] = job
        return job

    def _spawn(self, job: BuildJob, command: WebJobCommand) -> BuildJob:
        worker = threading.Thread(
            target=self._work, args=(job, command), name=f"build-{job.job_id}", daemon=True
        )
        worker.start()
        return job

    def get(self, job_id: str) -> BuildJob:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            raise WebUiError.unknown_job(job_id)
        return job

    def confirm(self, job_id: str, excluded_numbers: tuple[int, ...]) -> BuildJob:
        with self._lock:
            previous = self._jobs.get(job_id)
            if previous is None:
                raise WebUiError.unknown_job(job_id)
            if not previous.awaiting_confirmation():
                raise WebUiError.not_paused(job_id)
            job = self._register(previous.topic_slug)
            previous.mark_confirmed()
        command = ConfirmPlanCommand(
            topic_slug=previous.topic_slug, excluded_numbers=excluded_numbers
        )
        return self._spawn(job, command)

    def cancel(self, job_id: str) -> BuildJob:
        job = self.get(job_id)
        job.context.cancel.cancel()
        job.context.logger.event(MODULE_ID, "INFO", "build_cancel_requested", {})
        return job

    def cancel_all(self) -> None:
        with self._lock:
            active = [job for job in self._jobs.values() if job.is_active()]
        for job in active:
            job.context.cancel.cancel()

    def _prompt(self, job: BuildJob) -> OperatorPrompt:
        return WebOperatorPrompt(job.context, self.broker, job)

    def _work(self, job: BuildJob, command: WebJobCommand) -> None:
        logger = job.context.logger
        logger.event(MODULE_ID, "INFO", "build_worker_started", {"kind": command.kind})
        status: JobStatus = "failed"
        try:
            result = run_command(job.context, command, job.emit, self._prompt(job))
            status = _status_of(result)
        except Exception as error:
            logger.event(
                MODULE_ID,
                "ERROR",
                "build_worker_failed",
                {"error_type": type(error).__name__, "error": str(error)},
            )
            job.emit(
                WarningRaised(
                    run_id=job.context.run_id,
                    job_id=job.job_id,
                    staging_files_active=0,
                    message=f"The build stopped with an error ({type(error).__name__})",
                )
            )
            job.emit(
                RunFinished(
                    run_id=job.context.run_id,
                    job_id=job.job_id,
                    staging_files_active=0,
                    summary=_failed_summary(job, error),
                )
            )
        finally:
            logger.event(MODULE_ID, "INFO", "build_worker_finished", {"status": status})
            job.finish(status)
