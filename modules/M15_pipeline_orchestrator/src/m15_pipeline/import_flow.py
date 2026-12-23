from dataclasses import dataclass
from types import MappingProxyType
from urllib.parse import quote

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import Cancelled
from m04_embeddings.api import FakeEmbeddingEngine
from m04_embeddings.contracts import EmbeddingEngine, EmbeddingModelUnavailable
from m06_harvest_core.api import user_agent
from m11_staging_guard.api import NoExtendedAccess, limits_from_settings, open_staging_guard
from m11_staging_guard.contracts import BuildFolderBusy, DestinationPolicy, StagingDeleteFailed
from m13_content_extractor.api import extract
from m13_content_extractor.contracts import DetectedFormat, ExtractionOutcome, ExtractionRequest
from m14_knowledge_store.api import open_pack_reader, open_pack_writer, pack_exists
from m14_knowledge_store.contracts import (
    PackOpenRequest,
    PackStoreUnavailable,
    PackSummary,
    ReadingListEntry,
    SourceCommitRecord,
)
from m15_pipeline.contracts import (
    MODULE_ID,
    BuildStatus,
    BuildSummary,
    ImportLocalSourceCommand,
    PackNotFoundError,
    SourceOutcome,
)
from m15_pipeline.conversions import chunk_inputs, committed_verdict
from m15_pipeline.events import EventEmitter, SourceReport
from m15_pipeline.imported_work import (
    ImportedWork,
    KnownWorks,
    known_works,
    requested_ids,
    resolve_work,
)
from m15_pipeline.local_file import (
    LocalFile,
    LocalImportError,
    StagedCopy,
    checked_local_file,
    staged_copy,
)
from m15_pipeline.services import production_engine
from m15_pipeline.summary import RunTally, build_summary, finish_run

EXPECTED_FORMATS: MappingProxyType[str, frozenset[DetectedFormat]] = MappingProxyType(
    {
        ".pdf": frozenset({"pdf", "unknown"}),
        ".epub": frozenset({"epub", "unknown"}),
        ".md": frozenset({"markdown", "text", "unknown"}),
        ".txt": frozenset({"markdown", "text", "unknown"}),
    }
)


@dataclass(frozen=True)
class TargetPack:
    summary: PackSummary
    brief_hash: str
    known: KnownWorks


@dataclass(frozen=True)
class IndexedWork:
    entry: ReadingListEntry
    record: SourceCommitRecord


@dataclass(frozen=True)
class ImportJob:
    context: RuntimeContext
    command: ImportLocalSourceCommand
    emitter: EventEmitter
    source: LocalFile
    max_bytes: int


def _no_engine(model_id: str, dimensions: int) -> EmbeddingEngine | None:
    _ = (model_id, dimensions)
    return None


def _target_pack(context: RuntimeContext, topic_slug: str) -> TargetPack:
    reader = open_pack_reader(context, topic_slug, _no_engine)
    return TargetPack(
        summary=reader.summary(),
        brief_hash=reader.get_manifest().brief_hash,
        known=known_works(reader),
    )


def _engine_for(context: RuntimeContext, model_id: str) -> EmbeddingEngine:
    demo_engine = FakeEmbeddingEngine()
    if model_id == demo_engine.model_id:
        return demo_engine
    return production_engine(context, model_id)


def _extracted(
    job: ImportJob, work: ImportedWork, staged: StagedCopy, engine: EmbeddingEngine
) -> ExtractionOutcome:
    request = ExtractionRequest(
        canonical_id=work.entry.canonical_id,
        file_path=staged.path,
        source_title=work.entry.title,
        source_kind=work.entry.source_kind,
        language_hint=work.language,
        hint_from_record=work.language is not None,
    )
    outcome = extract(job.context, request, engine.count_tokens)
    verdict = outcome.verdict
    if verdict.detected_format not in EXPECTED_FORMATS[job.source.suffix]:
        raise LocalImportError.content_mismatch(job.source.name, verdict.detected_format)
    if not verdict.passed:
        detail = verdict.detail or verdict.verdict_code
        raise LocalImportError.unreadable(job.source.name, detail)
    return outcome


def _commit_record(
    job: ImportJob, work: ImportedWork, staged: StagedCopy, outcome: ExtractionOutcome
) -> SourceCommitRecord:
    entry = work.entry
    return SourceCommitRecord(
        canonical_id=entry.canonical_id,
        title=entry.title,
        authors=entry.authors,
        publication_year=entry.publication_year,
        doi=entry.doi,
        isbn=entry.isbn,
        arxiv_id=work.arxiv_id,
        license_label=work.license_label,
        source_kind=entry.source_kind,
        acquisition_channel="local_import",
        resolved_url=f"file:///{quote(job.source.name)}",
        sha256_hex=staged.sha256_hex,
        byte_size=staged.byte_size,
        verdict_code=committed_verdict(outcome),
        language=work.language,
        linked_documents=outcome.linked_documents,
        full_markdown=outcome.full_markdown or "",
        chunks=chunk_inputs(outcome),
    )


def _store(job: ImportJob, pack: TargetPack, engine: EmbeddingEngine, indexed: IndexedWork) -> None:
    summary = pack.summary
    request = PackOpenRequest(
        topic_slug=summary.topic_slug,
        canonical_title=summary.canonical_title,
        brief_hash=pack.brief_hash,
        execution_mode=summary.execution_mode,
    )
    job.emitter.stage("store")
    with open_pack_writer(job.context, request, engine) as writer:
        writer.commit_source(indexed.record)
        writer.upsert_reading_list((indexed.entry,))
        if summary.sealed:
            writer.seal()


def _import_staged(job: ImportJob, pack: TargetPack, engine: EmbeddingEngine) -> ImportedWork:
    with staged_copy(job.context, job.source, job.max_bytes) as staged:
        job.emitter.stage("extract")
        work = resolve_work(job.command, pack.known, staged.sha256_hex, job.source.path.stem)
        outcome = _extracted(job, work, staged, engine)
        job.context.cancel.raise_if_cancelled()
        record = _commit_record(job, work, staged, outcome)
        _store(job, pack, engine, IndexedWork(work.entry, record))
    return work


def _import_file(
    context: RuntimeContext, command: ImportLocalSourceCommand, emitter: EventEmitter
) -> ImportedWork:
    limits = limits_from_settings(context)
    source = checked_local_file(context, command.file_path, limits.max_bytes)
    requested_ids(command)
    pack = _target_pack(context, command.topic_slug)
    engine = _engine_for(context, pack.summary.embedding_model)
    job = ImportJob(context, command, emitter, source, limits.max_bytes)
    policy = DestinationPolicy(user_agent=user_agent(context))
    with open_staging_guard(context, limits, policy, NoExtendedAccess()):
        return _import_staged(job, pack, engine)


def _finished(
    context: RuntimeContext,
    topic_slug: str,
    emitter: EventEmitter,
    report: SourceReport,
    failure_message: str | None = None,
) -> BuildSummary:
    tally = RunTally(planned=1)
    tally.add(report)
    emitter.source_finished(report)
    status: BuildStatus = "completed" if failure_message is None else "failed"
    return finish_run(emitter, build_summary(context, topic_slug, status, tally, failure_message))


def _refused(
    context: RuntimeContext,
    command: ImportLocalSourceCommand,
    emitter: EventEmitter,
    error: Exception,
) -> BuildSummary:
    rejected = isinstance(error, LocalImportError)
    reason_code = error.reason_code if isinstance(error, LocalImportError) else type(error).__name__
    outcome: SourceOutcome = "rejected" if rejected else "failed"
    context.logger.event(
        MODULE_ID,
        "WARNING",
        "local_import_refused",
        {"topic_slug": command.topic_slug, "reason_code": reason_code, "error": str(error)},
    )
    report = SourceReport(1, command.file_path.name, outcome, reason_code)
    return _finished(context, command.topic_slug, emitter, report, str(error))


def run_import(
    context: RuntimeContext, command: ImportLocalSourceCommand, emitter: EventEmitter
) -> BuildSummary:
    slug = command.topic_slug
    if not pack_exists(context, slug):
        context.logger.event(MODULE_ID, "WARNING", "pack_not_found", {"topic_slug": slug})
        raise PackNotFoundError(slug)
    emitter.source_started(1, 1, command.title or command.file_path.name)
    try:
        work = _import_file(context, command, emitter)
    except Cancelled:
        context.logger.event(MODULE_ID, "WARNING", "local_import_cancelled", {"topic_slug": slug})
        return finish_run(emitter, build_summary(context, slug, "cancelled", RunTally(planned=1)))
    except (
        LocalImportError,
        PackStoreUnavailable,
        EmbeddingModelUnavailable,
        BuildFolderBusy,
        StagingDeleteFailed,
        OSError,
    ) as error:
        return _refused(context, command, emitter, error)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "local_import_committed",
        {"topic_slug": slug, "canonical_id": work.entry.canonical_id},
    )
    return _finished(context, slug, emitter, SourceReport(1, work.entry.title, "committed"))
