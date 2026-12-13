import queue
import threading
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
    WarningRaised,
)
from m17_web_ui.contracts import MODULE_ID, JobStatus, WebBuildJobResponse, WebUiError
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

    @property
    def job_id(self) -> str:
        return self.context.job_id or ""

    @property
    def status(self) -> JobStatus:
        with self._lock:
            return self._status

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


class JobRegistry:
    def __init__(self, context: RuntimeContext, broker: HandoffBroker) -> None:
        self._context = context
        self.broker = broker
        self._lock = threading.Lock()
        self._jobs: dict[str, BuildJob] = {}

    def start(self, command: WebJobCommand, topic_slug: str) -> BuildJob:
        with self._lock:
            if any(existing.is_active() for existing in self._jobs.values()):
                raise WebUiError.busy()
            job = BuildJob(self._context.for_job("build"), topic_slug)
            self._jobs[job.job_id] = job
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
        previous = self.get(job_id)
        if previous.status != "paused_for_review":
            raise WebUiError.not_paused(job_id)
        command = ConfirmPlanCommand(
            topic_slug=previous.topic_slug, excluded_numbers=excluded_numbers
        )
        return self.start(command, previous.topic_slug)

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
        finally:
            logger.event(MODULE_ID, "INFO", "build_worker_finished", {"status": status})
            job.finish(status)
