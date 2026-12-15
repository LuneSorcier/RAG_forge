from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from urllib.parse import urlsplit

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import Cancelled, LanguageCode
from m04_embeddings.contracts import EmbeddingEngine
from m10_acquisition_planner.contracts import PlannedSourceItem
from m11_staging_guard.contracts import (
    AcquisitionTarget,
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
    single_link_target,
)
from m15_pipeline.events import EventEmitter, SourceReport
from m15_pipeline.topic_check import OFF_TOPIC_CODE, check_topic

OFF_TOPIC_DETAIL: str = "The text does not match the research topic"
HTML_FOLLOWUP_VERDICTS: frozenset[str] = frozenset(
    {"REJECTED_HTML_ERROR_PAGE", "REJECTED_EMPTY_OR_STUB"}
)
FOLLOWUP_DOC_SUFFIXES: tuple[str, ...] = (".pdf", ".epub")
FOLLOWUP_PDF_MARKERS: tuple[str, ...] = ("/pdf/", "/bitstreams/", "/download/")
MAX_LINKED_FOLLOWUPS: int = 2
OUTCOME_PRIORITY: MappingProxyType[str, int] = MappingProxyType(
    {"skipped_unavailable": 1, "failed": 2, "rejected": 3, "deferred_human": 4}
)


@dataclass(frozen=True)
class SourceRunSetup:
    context: RuntimeContext
    guard: StagingGuard
    writer: PackWriter
    engine: EmbeddingEngine
    emitter: EventEmitter
    settings: BuildSettings
    topic_query: str
    min_topic_similarity: float | None = None
    localized_topic_queries: Mapping[LanguageCode, str] = MappingProxyType({})


@dataclass(frozen=True)
class _AttemptResult:
    committed: SourceReport | None = None
    note: OutcomeNote | None = None
    artifact: StagedArtifact | None = None
    followup_urls: tuple[str, ...] = ()


def _is_direct_pdf_or_epub(url: str) -> bool:
    try:
        path = urlsplit(url.strip()).path.lower()
    except ValueError:
        return False
    return path.endswith(FOLLOWUP_DOC_SUFFIXES) or any(m in path for m in FOLLOWUP_PDF_MARKERS)


def _direct_doc_followups(outcome: ExtractionOutcome, tried_urls: set[str]) -> tuple[str, ...]:
    if (
        outcome.verdict.detected_format != "html"
        or outcome.verdict.verdict_code not in HTML_FOLLOWUP_VERDICTS
    ):
        return ()
    candidates: list[str] = []
    for raw_url in outcome.linked_documents:
        cleaned = raw_url.strip()
        if (
            cleaned
            and cleaned not in tried_urls
            and cleaned not in candidates
            and _is_direct_pdf_or_epub(cleaned)
        ):
            candidates.append(cleaned)
            if len(candidates) >= MAX_LINKED_FOLLOWUPS:
                break
    return tuple(candidates)


def _failure_rank(note: OutcomeNote) -> int:
    if note.outcome == "rejected" and note.reason_code == OFF_TOPIC_CODE:
        return OUTCOME_PRIORITY["rejected"] + 1
    return OUTCOME_PRIORITY[note.outcome]


def _should_try_extended(best: tuple[OutcomeNote, StagedArtifact | None] | None) -> bool:
    if best is None:
        return True
    note = best[0]
    return note.outcome != "deferred_human" and note.reason_code != OFF_TOPIC_CODE


def _better_failure(
    current: tuple[OutcomeNote, StagedArtifact | None] | None,
    candidate: _AttemptResult,
) -> tuple[OutcomeNote, StagedArtifact | None] | None:
    if candidate.note is None:
        return current
    if current is None:
        return (candidate.note, candidate.artifact)
    if _failure_rank(candidate.note) > _failure_rank(current[0]):
        return (candidate.note, candidate.artifact)
    return current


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
        tried_urls: set[str] = set()
        best: tuple[OutcomeNote, StagedArtifact | None] | None = None
        for link in item.download_links:
            cleaned = link.url.strip()
            if not cleaned or cleaned in tried_urls:
                continue
            tried_urls.add(cleaned)
            target = single_link_target(item, cleaned, link.channel)
            attempt = self._try_target(item, target, tried_urls, allow_followups=True)
            if attempt.committed is not None:
                return attempt.committed
            best = _better_failure(best, attempt)
            committed, best = self._try_followups(item, attempt.followup_urls, tried_urls, best)
            if committed is not None:
                return committed
        if _should_try_extended(best):
            ext_attempt = self._try_target(
                item, acquisition_target(item, ()), tried_urls, allow_followups=False
            )
            if ext_attempt.committed is not None:
                return ext_attempt.committed
            best = _better_failure(best, ext_attempt)
        note, artifact = best or (
            OutcomeNote("skipped_unavailable", "unavailable", "No download links available"),
            None,
        )
        return self._record(item, note, artifact)

    def _try_target(
        self,
        item: PlannedSourceItem,
        target: AcquisitionTarget,
        tried_urls: set[str],
        *,
        allow_followups: bool,
    ) -> _AttemptResult:
        self._setup.emitter.stage("download")
        with self._setup.guard.acquire(target) as staging:
            artifact = staging.artifact
            if staging.status != "staged" or artifact is None:
                return _AttemptResult(note=_staging_note(staging))
            return self._extract_and_evaluate(
                item, artifact, tried_urls, allow_followups=allow_followups
            )

    def _try_followups(
        self,
        item: PlannedSourceItem,
        followups: tuple[str, ...],
        tried_urls: set[str],
        best: tuple[OutcomeNote, StagedArtifact | None] | None,
    ) -> tuple[SourceReport | None, tuple[OutcomeNote, StagedArtifact | None] | None]:
        if followups:
            self._setup.context.logger.event(
                MODULE_ID,
                "INFO",
                "linked_document_followup",
                {"canonical_id": item.canonical_id, "count": len(followups)},
            )
        for url in followups:
            tried_urls.add(url)
            attempt = self._try_target(
                item, single_link_target(item, url), tried_urls, allow_followups=False
            )
            if attempt.committed is not None:
                return attempt.committed, best
            best = _better_failure(best, attempt)
        return None, best

    def _extract_and_evaluate(
        self,
        item: PlannedSourceItem,
        artifact: StagedArtifact,
        tried_urls: set[str],
        *,
        allow_followups: bool,
    ) -> _AttemptResult:
        setup = self._setup
        setup.emitter.stage("extract")
        outcome = extract(
            setup.context, extraction_request(item, artifact), setup.engine.count_tokens
        )
        verdict = outcome.verdict
        if not verdict.passed:
            detail = verdict.detail or verdict.verdict_code
            note = OutcomeNote("rejected", verdict.verdict_code, detail, verdict.verdict_code)
            followups = _direct_doc_followups(outcome, tried_urls) if allow_followups else ()
            return _AttemptResult(note=note, artifact=artifact, followup_urls=followups)
        if not self._on_topic(item, outcome):
            note = OutcomeNote("rejected", OFF_TOPIC_CODE, OFF_TOPIC_DETAIL, verdict.verdict_code)
            return _AttemptResult(note=note, artifact=artifact)
        setup.emitter.stage("store")
        setup.writer.commit_source(commit_record(item, artifact, outcome))
        return _AttemptResult(
            committed=SourceReport(number=item.rank, title=item.title, outcome="committed")
        )

    def _topic_threshold(self, item: PlannedSourceItem) -> float:
        setup = self._setup
        base = (
            setup.min_topic_similarity
            if setup.min_topic_similarity is not None
            else setup.settings.min_topic_similarity
        )
        if item.llm_score is None:
            return max(base, setup.settings.fallback_min_topic_similarity)
        return base

    def _on_topic(self, item: PlannedSourceItem, outcome: ExtractionOutcome) -> bool:
        setup = self._setup
        logger = setup.context.logger
        if item.language is not None and item.language in setup.settings.topic_check_skip_languages:
            payload = {"canonical_id": item.canonical_id, "language": item.language}
            logger.event(MODULE_ID, "INFO", "topic_check_skipped", payload)
            return True
        texts = tuple(chunk.markdown_text for chunk in outcome.chunks)
        minimum = self._topic_threshold(item)
        localized = (
            setup.localized_topic_queries.get(item.language) if item.language is not None else None
        )
        extra = (localized,) if localized else ()
        verdict = check_topic(setup.engine, setup.topic_query, texts, minimum, extra)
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
