from dataclasses import dataclass

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import CanonicalSourceId
from m04_embeddings.api import FakeEmbeddingEngine
from m14_knowledge_store.api import open_pack_reader, open_pack_writer
from m14_knowledge_store.contracts import (
    PackOpenRequest,
    PackReader,
    ReadingListEntry,
    SourceOutcomeRecord,
)
from m15_pipeline.api import run_command
from m15_pipeline.contracts import (
    ImportLocalSourceCommand,
    OperatorDecision,
    OperatorNotice,
    OperatorPrompt,
    PipelineEvent,
    PipelineResult,
)

IMPORT_PACK_SLUG: str = "sociocracy-pack"
LISTED_BOOK_ISBN: str = "9781949183009"
LISTED_BOOK_ID: str = "isbn:9781949183009"


class SkippingPrompt(OperatorPrompt):
    def ask(self, notice: OperatorNotice) -> OperatorDecision:
        _ = notice
        return OperatorDecision(action="skip")


@dataclass(frozen=True)
class ImportRun:
    result: PipelineResult
    events: tuple[PipelineEvent, ...]
    files_left_in_staging: int

    @property
    def peak_staged_files(self) -> int:
        return max(event.staging_files_active for event in self.events)


def seed_import_pack(context: RuntimeContext) -> None:
    request = PackOpenRequest(
        topic_slug=IMPORT_PACK_SLUG, canonical_title="Sociocracy", brief_hash="b"
    )
    entry = ReadingListEntry(
        canonical_id=CanonicalSourceId(LISTED_BOOK_ID),
        title="Many Voices One Song",
        authors=("Ted J. Rau",),
        publication_year=2018,
        source_kind="book",
        isbn=LISTED_BOOK_ISBN,
        doi=None,
        rationale="Seminal handbook",
        status="cataloged_full_text_needed",
        lookup_links=("https://search.worldcat.org/isbn/9781949183009",),
    )
    outcome = SourceOutcomeRecord(
        canonical_id=entry.canonical_id,
        title=entry.title,
        authors=entry.authors,
        source_kind="book",
        outcome="skipped_unavailable",
        reason_code="unavailable",
        detail="No open copy",
        publication_year=entry.publication_year,
        isbn=entry.isbn,
        license_label="All rights reserved",
    )
    with open_pack_writer(context, request, FakeEmbeddingEngine()) as writer:
        writer.upsert_reading_list((entry,))
        writer.record_outcome(outcome)
        writer.seal()


def import_pack_reader(context: RuntimeContext) -> PackReader:
    return open_pack_reader(context, IMPORT_PACK_SLUG, lambda _model, _size: None)


def staged_file_count(context: RuntimeContext) -> int:
    return sum(1 for item in context.paths.staging_dir.rglob("*") if item.is_file())


def run_import_command(context: RuntimeContext, command: ImportLocalSourceCommand) -> ImportRun:
    events: list[PipelineEvent] = []
    result = run_command(context.for_job("import"), command, events.append, SkippingPrompt())
    return ImportRun(result, tuple(events), staged_file_count(context))
