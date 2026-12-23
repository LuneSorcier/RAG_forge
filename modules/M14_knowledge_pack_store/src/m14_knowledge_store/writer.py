import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import override

import sqlite_vec

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import CanonicalSourceId
from m04_embeddings.contracts import EmbeddingEngine
from m14_knowledge_store.bibliography import read_entries, upsert_entries
from m14_knowledge_store.connection import open_write_connection
from m14_knowledge_store.contracts import (
    MODULE_ID,
    PACK_FORMAT_VERSION,
    CommitReceipt,
    OutcomeSummary,
    PackOpenRequest,
    PackStoreUnavailable,
    PackWriter,
    ReadingListEntry,
    SourceCommitRecord,
    SourceOutcomeRecord,
)
from m14_knowledge_store.errors import (
    corrupt_pack,
    incomplete_pack,
    invalid_dimensions,
    other_dimensions,
    other_model,
    wrong_vector_count,
)
from m14_knowledge_store.exports import write_exports
from m14_knowledge_store.records import (
    chunk_id_for,
    committed_source_values,
    corpus_file_for,
    outcome_source_values,
    text_tuple_json,
    utc_stamp,
)
from m14_knowledge_store.schema import (
    create_schema,
    delete_meta,
    delete_source_content,
    ensure_bibliography,
    has_schema,
    read_meta,
    transaction,
    upsert_source,
    write_meta,
)
from m14_knowledge_store.search_text import search_form

DATABASE_FILE: str = "index.sqlite"
REQUIRED_META_KEYS: tuple[str, ...] = ("topic_slug", "embedding_model", "embedding_dimensions")


class SqlitePackWriter(PackWriter):
    def __init__(
        self, connection: sqlite3.Connection, context: RuntimeContext, engine: EmbeddingEngine
    ) -> None:
        self._connection = connection
        self._context = context
        self._engine = engine
        self._pack_dir = context.paths.knowledge_bases_dir / read_meta(connection)["topic_slug"]

    @override
    def committed_ids(self) -> frozenset[CanonicalSourceId]:
        rows = self._connection.execute(
            "SELECT canonical_id FROM sources WHERE outcome = 'committed'"
        )
        return frozenset(CanonicalSourceId(str(row[0])) for row in rows)

    @override
    def recorded_outcomes(self) -> tuple[OutcomeSummary, ...]:
        rows = self._connection.execute(
            "SELECT canonical_id, outcome FROM sources ORDER BY recorded_utc, rowid"
        )
        return tuple(
            OutcomeSummary.model_validate({"canonical_id": row[0], "outcome": row[1]})
            for row in rows
        )

    @override
    def commit_source(self, record: SourceCommitRecord) -> CommitReceipt:
        corpus_file = corpus_file_for(record.title, record.canonical_id)
        token_counts = [self._engine.count_tokens(chunk.text) for chunk in record.chunks]
        stamp = utc_stamp(self._context.clock.now_utc())
        with transaction(self._connection) as connection:
            delete_source_content(connection, record.canonical_id)
            upsert_source(connection, committed_source_values(record, corpus_file, stamp))
            connection.execute(
                "INSERT INTO source_markdown(canonical_id, text) VALUES (?, ?)",
                (record.canonical_id, record.full_markdown),
            )
            rowids = [
                self._insert_chunk(connection, record, position, tokens)
                for position, tokens in enumerate(token_counts)
            ]
            self._insert_vectors(connection, record, rowids)
            delete_meta(connection, "sealed_utc")
        write_exports(self._connection, self._pack_dir)
        self._log("source_committed", record.canonical_id, len(rowids))
        return CommitReceipt(
            canonical_id=record.canonical_id, chunk_count=len(rowids), corpus_file=corpus_file
        )

    @override
    def record_outcome(self, record: SourceOutcomeRecord) -> None:
        stamp = utc_stamp(self._context.clock.now_utc())
        with transaction(self._connection) as connection:
            delete_source_content(connection, record.canonical_id)
            upsert_source(connection, outcome_source_values(record, stamp))
            delete_meta(connection, "sealed_utc")
        write_exports(self._connection, self._pack_dir)
        self._context.logger.event(
            MODULE_ID,
            "INFO",
            "outcome_recorded",
            {
                "canonical_id": record.canonical_id,
                "outcome": record.outcome,
                "reason_code": record.reason_code,
            },
        )

    @override
    def upsert_reading_list(self, entries: tuple[ReadingListEntry, ...]) -> None:
        with transaction(self._connection) as connection:
            upsert_entries(connection, entries)
        write_exports(self._connection, self._pack_dir)
        self._context.logger.event(
            MODULE_ID, "INFO", "reading_list_updated", {"entries": len(entries)}
        )

    @override
    def reading_list(self) -> tuple[ReadingListEntry, ...]:
        return read_entries(self._connection)

    @override
    def save_plan_text(self, text: str) -> None:
        with transaction(self._connection) as connection:
            connection.execute("INSERT OR REPLACE INTO plan(id, text) VALUES (1, ?)", (text,))
        write_exports(self._connection, self._pack_dir)
        self._context.logger.event(MODULE_ID, "INFO", "plan_saved", {"characters": len(text)})

    @override
    def load_plan_text(self) -> str | None:
        row = self._connection.execute("SELECT text FROM plan WHERE id = 1").fetchone()
        return None if row is None else str(row[0])

    @override
    def seal(self) -> None:
        stamp = utc_stamp(self._context.clock.now_utc())
        with transaction(self._connection) as connection:
            write_meta(connection, {"sealed_utc": stamp})
        write_exports(self._connection, self._pack_dir)
        self._context.logger.event(MODULE_ID, "INFO", "pack_sealed", {"sealed_utc": stamp})

    def _insert_chunk(
        self,
        connection: sqlite3.Connection,
        record: SourceCommitRecord,
        position: int,
        tokens: int,
    ) -> int:
        chunk = record.chunks[position]
        cursor = connection.execute(
            "INSERT INTO chunks(chunk_id, canonical_id, chunk_index, heading_path, page_start, "
            "page_end, token_count, text) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                chunk_id_for(record.canonical_id, chunk.chunk_index),
                record.canonical_id,
                chunk.chunk_index,
                text_tuple_json(chunk.heading_path),
                chunk.page_start,
                chunk.page_end,
                tokens,
                chunk.text,
            ),
        )
        rowid = int(cursor.lastrowid or 0)
        connection.execute(
            "INSERT INTO chunks_fts(rowid, search_text, search_heading) VALUES (?, ?, ?)",
            (rowid, search_form(chunk.text), search_form(" / ".join(chunk.heading_path))),
        )
        return rowid

    def _insert_vectors(
        self, connection: sqlite3.Connection, record: SourceCommitRecord, rowids: list[int]
    ) -> None:
        batch = self._engine.embed([chunk.text for chunk in record.chunks], "passage")
        if len(batch.vectors) != len(rowids):
            raise wrong_vector_count()
        for rowid, vector in zip(rowids, batch.vectors, strict=True):
            connection.execute(
                "INSERT INTO chunk_vectors(rowid, embedding) VALUES (?, ?)",
                (rowid, sqlite_vec.serialize_float32(list(vector))),
            )

    def _log(self, event: str, canonical_id: str, chunk_count: int) -> None:
        self._context.logger.event(
            MODULE_ID, "INFO", event, {"canonical_id": canonical_id, "chunk_count": chunk_count}
        )


def _initial_meta(
    context: RuntimeContext, request: PackOpenRequest, engine: EmbeddingEngine
) -> dict[str, str]:
    return {
        "pack_format_version": PACK_FORMAT_VERSION,
        "topic_slug": request.topic_slug,
        "canonical_title": request.canonical_title,
        "brief_hash": request.brief_hash,
        "execution_mode": request.execution_mode,
        "embedding_model": engine.model_id,
        "embedding_dimensions": str(engine.dimensions),
        "created_utc": utc_stamp(context.clock.now_utc()),
    }


def _prepare(
    connection: sqlite3.Connection,
    context: RuntimeContext,
    request: PackOpenRequest,
    engine: EmbeddingEngine,
) -> None:
    if engine.dimensions < 1:
        raise invalid_dimensions(engine.dimensions)
    if not has_schema(connection):
        create_schema(connection, engine.dimensions, _initial_meta(context, request, engine))
        return
    meta = read_meta(connection)
    if any(key not in meta for key in REQUIRED_META_KEYS):
        raise incomplete_pack(request.topic_slug)
    if meta.get("embedding_model") != engine.model_id:
        raise other_model(meta.get("embedding_model"))
    if meta.get("embedding_dimensions") != str(engine.dimensions):
        raise other_dimensions(meta.get("embedding_dimensions"))
    ensure_bibliography(connection)


def _discard_new_pack(pack_dir: Path, database_file: Path) -> None:
    database_file.unlink(missing_ok=True)
    if not any(pack_dir.iterdir()):
        pack_dir.rmdir()


def _open_writer_connection(
    context: RuntimeContext,
    request: PackOpenRequest,
    engine: EmbeddingEngine,
    database_file: Path,
    *,
    existed: bool,
) -> sqlite3.Connection:
    connection: sqlite3.Connection | None = None
    try:
        connection = open_write_connection(database_file)
        _prepare(connection, context, request, engine)
    except (PackStoreUnavailable, sqlite3.Error) as error:
        if connection is not None:
            connection.close()
        if not existed:
            _discard_new_pack(database_file.parent, database_file)
        if isinstance(error, sqlite3.Error):
            raise corrupt_pack(request.topic_slug) from error
        raise
    return connection


@contextmanager
def writer_session(
    context: RuntimeContext, request: PackOpenRequest, engine: EmbeddingEngine
) -> Iterator[PackWriter]:
    pack_dir: Path = context.paths.knowledge_bases_dir / request.topic_slug
    database_file = pack_dir / DATABASE_FILE
    existed = database_file.is_file()
    pack_dir.mkdir(parents=True, exist_ok=True)
    connection = _open_writer_connection(context, request, engine, database_file, existed=existed)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "pack_writer_opened",
        {"topic_slug": request.topic_slug, "embedding_model": engine.model_id},
    )
    try:
        yield SqlitePackWriter(connection, context, engine)
    finally:
        connection.close()
        context.logger.event(
            MODULE_ID, "INFO", "pack_writer_closed", {"topic_slug": request.topic_slug}
        )
