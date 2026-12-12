from dataclasses import dataclass

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import Cancelled
from m04_embeddings.contracts import EmbeddingEngine
from m10_acquisition_planner.contracts import PlannedSourceItem
from m11_staging_guard.contracts import (
    BuildFolderBusy,
    StagedArtifact,
    StagingDeleteFailed,
    StagingGuard,
    StagingOutcome,
)
from m13_content_extractor.api import extract
from m13_content_extractor.contracts import ExtractionOutcome
from m14_knowledge_store.contracts import PackWriter
from m15_pipeline.contracts import MODULE_ID, BuildSettings
from m15_pipeline.conversions import (
    OutcomeNote,
    acquisition_target,
    commit_record,
    extraction_request,
    outcome_record,
)
from m15_pipeline.events import EventEmitter, SourceReport
from m15_pipeline.topic_check import OFF_TOPIC_CODE, check_topic

OFF_TOPIC_DETAIL: str = "The text does not match the research topic"


@dataclass(frozen=True)
class SourceRunSetup:
    context: RuntimeContext
    guard: StagingGuard
    writer: PackWriter
    engine: EmbeddingEngine
    emitter: EventEmitter
    settings: BuildSettings
    topic_query: str


def _staging_note(staging: StagingOutcome) -> OutcomeNote:
    detail = staging.failure_reason or staging.status
    if staging.status == "unavailable":
        return OutcomeNote("skipped_unavailable", "unavailable", detail)
    if staging.status == "deferred_human":
        return OutcomeNote("deferred_human", "deferred_human", detail)
    if staging.status == "staged":
        return OutcomeNote("failed", "staged_without_file", detail)
    return OutcomeNote("failed", staging.status, detail)


class SourceRunner:
    def __init__(self, setup: SourceRunSetup) -> None:
        self._setup = setup

    def run(self, item: PlannedSourceItem, total: int) -> SourceReport:
        self._setup.emitter.source_started(item.rank, total, item.title)
        try:
            report = self._acquire(item)
        except (Cancelled, StagingDeleteFailed, BuildFolderBusy):
            raise
        except Exception as error:
            self._setup.context.logger.event(
                MODULE_ID,
                "ERROR",
                "source_error",
                {"canonical_id": item.canonical_id, "error": type(error).__name__},
            )
            note = OutcomeNote("failed", "error", type(error).__name__)
            report = self._record(item, note, None)
        self._setup.emitter.source_finished(report)
        return report

    def _acquire(self, item: PlannedSourceItem) -> SourceReport:
        self._setup.emitter.stage("download")
        with self._setup.guard.acquire(acquisition_target(item)) as staging:
            artifact = staging.artifact
            if staging.status != "staged" or artifact is None:
                return self._record(item, _staging_note(staging), None)
            return self._extract_and_store(item, artifact)

    def _extract_and_store(self, item: PlannedSourceItem, artifact: StagedArtifact) -> SourceReport:
        setup = self._setup
        setup.emitter.stage("extract")
        request = extraction_request(item, artifact)
        outcome = extract(setup.context, request, setup.engine.count_tokens)
        verdict = outcome.verdict
        if not verdict.passed:
            detail = verdict.detail or verdict.verdict_code
            note = OutcomeNote("rejected", verdict.verdict_code, detail, verdict.verdict_code)
            return self._record(item, note, artifact)
        if not self._on_topic(item, outcome):
            note = OutcomeNote("rejected", OFF_TOPIC_CODE, OFF_TOPIC_DETAIL, verdict.verdict_code)
            return self._record(item, note, artifact)
        setup.emitter.stage("store")
        setup.writer.commit_source(commit_record(item, artifact, outcome))
        return SourceReport(number=item.rank, title=item.title, outcome="committed")

    def _on_topic(self, item: PlannedSourceItem, outcome: ExtractionOutcome) -> bool:
        setup = self._setup
        logger = setup.context.logger
        if item.language is not None and item.language in setup.settings.topic_check_skip_languages:
            payload = {"canonical_id": item.canonical_id, "language": item.language}
            logger.event(MODULE_ID, "INFO", "topic_check_skipped", payload)
            return True
        texts = tuple(chunk.markdown_text for chunk in outcome.chunks)
        verdict = check_topic(
            setup.engine, setup.topic_query, texts, setup.settings.min_topic_similarity
        )
        logger.event(
            MODULE_ID,
            "INFO",
            "topic_checked",
            {
                "canonical_id": item.canonical_id,
                "relevance": round(verdict.relevance, 4),
                "passed": verdict.passed,
            },
        )
        return verdict.passed

    def _record(
        self, item: PlannedSourceItem, note: OutcomeNote, artifact: StagedArtifact | None
    ) -> SourceReport:
        self._setup.emitter.stage("store")
        self._setup.writer.record_outcome(outcome_record(item, note, artifact))
        return SourceReport(
            number=item.rank, title=item.title, outcome=note.outcome, reason_code=note.reason_code
        )
