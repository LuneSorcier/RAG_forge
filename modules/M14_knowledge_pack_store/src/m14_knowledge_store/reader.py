import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, override

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import CanonicalSourceId
from m04_embeddings.contracts import EmbeddingEngine
from m14_knowledge_store.bibliography import read_entries
from m14_knowledge_store.connection import open_read_connection
from m14_knowledge_store.contracts import (
    MODULE_ID,
    HybridQueryRequest,
    HybridQueryResponse,
    PackReader,
    PackSummary,
    ProvenanceManifest,
    ReadingListView,
    RetrievalSettings,
    SourceSummary,
)
from m14_knowledge_store.errors import corrupt_pack, missing_pack
from m14_knowledge_store.exports import build_manifest
from m14_knowledge_store.retrieval import (
    build_hits,
    effective_top_k,
    fuse_rankings,
    keyword_candidates,
    semantic_candidates,
)
from m14_knowledge_store.schema import read_meta
from m14_knowledge_store.writer import DATABASE_FILE

type EngineFactory = Callable[[str, int], EmbeddingEngine | None]


@contextmanager
def read_session(database_file: Path) -> Iterator[tuple[sqlite3.Connection, bool]]:
    if not database_file.is_file():
        raise missing_pack(database_file.parent.name)
    try:
        connection, vector_loaded = open_read_connection(database_file)
    except sqlite3.Error as error:
        raise corrupt_pack(database_file.parent.name) from error
    try:
        yield connection, vector_loaded
    except (sqlite3.Error, KeyError, ValueError) as error:
        raise corrupt_pack(database_file.parent.name) from error
    finally:
        connection.close()


def summary_from(connection: sqlite3.Connection) -> PackSummary:
    meta = read_meta(connection)
    source_count = connection.execute(
        "SELECT count(*) FROM sources WHERE outcome = 'committed'"
    ).fetchone()[0]
    chunk_count = connection.execute("SELECT count(*) FROM chunks").fetchone()[0]
    return PackSummary.model_validate(
        {
            "topic_slug": meta["topic_slug"],
            "canonical_title": meta["canonical_title"],
            "source_count": int(source_count),
            "chunk_count": int(chunk_count),
            "embedding_model": meta["embedding_model"],
            "execution_mode": meta.get("execution_mode", "full_auto"),
            "sealed": "sealed_utc" in meta,
        }
    )


class SqlitePackReader(PackReader):
    def __init__(
        self, context: RuntimeContext, database_file: Path, engine: EmbeddingEngine | None
    ) -> None:
        self._context = context
        self._database_file = database_file
        self._engine = engine
        self._settings = context.section("retrieval", RetrievalSettings)

    @override
    def search(self, request: HybridQueryRequest) -> HybridQueryResponse:
        limit = self._settings.candidates_per_arm
        with read_session(self._database_file) as (connection, vector_loaded):
            meta = read_meta(connection)
            engine = self._engine if vector_loaded else None
            keyword = keyword_candidates(connection, request.query_text, limit)
            semantic = (
                semantic_candidates(connection, engine, request.query_text, limit)
                if engine is not None
                else []
            )
            fused = fuse_rankings(keyword, semantic, self._settings.rrf_k)
            fused = fused[: effective_top_k(request.top_k, self._settings)]
            titles = {
                str(cid): str(title)
                for cid, title in connection.execute("SELECT canonical_id, title FROM sources")
            }
            hits = build_hits(connection, fused, titles, request.query_text)
        mode: Literal["hybrid", "keyword_only"] = "hybrid" if engine else "keyword_only"
        self._context.logger.event(
            MODULE_ID,
            "INFO",
            "pack_searched",
            {"topic_slug": meta["topic_slug"], "retrieval_mode": mode, "hits": len(hits)},
        )
        return HybridQueryResponse(
            topic_slug=meta["topic_slug"],
            embedding_model=meta["embedding_model"],
            retrieval_mode=mode,
            hits=hits,
        )

    @override
    def list_sources(self) -> tuple[SourceSummary, ...]:
        with read_session(self._database_file) as (connection, _):
            rows = connection.execute(
                "SELECT canonical_id, title, outcome, chunk_count FROM sources "
                "ORDER BY recorded_utc, rowid"
            ).fetchall()
        return tuple(
            SourceSummary.model_validate(
                {"canonical_id": cid, "title": title, "outcome": outcome, "chunk_count": count}
            )
            for cid, title, outcome, count in rows
        )

    @override
    def get_source_markdown(self, canonical_id: CanonicalSourceId) -> str | None:
        with read_session(self._database_file) as (connection, _):
            row = connection.execute(
                "SELECT text FROM source_markdown WHERE canonical_id = ?", (canonical_id,)
            ).fetchone()
        return None if row is None else str(row[0])

    @override
    def get_manifest(self) -> ProvenanceManifest:
        with read_session(self._database_file) as (connection, _):
            return build_manifest(connection)

    @override
    def reading_list(self) -> ReadingListView:
        with read_session(self._database_file) as (connection, _):
            return ReadingListView(
                topic_slug=read_meta(connection)["topic_slug"], entries=read_entries(connection)
            )

    @override
    def summary(self) -> PackSummary:
        with read_session(self._database_file) as (connection, _):
            return summary_from(connection)


def _usable_engine(
    meta: dict[str, str], engine_factory: EngineFactory, *, vector_loaded: bool
) -> EmbeddingEngine | None:
    if not vector_loaded:
        return None
    model_id = meta["embedding_model"]
    dimensions = int(meta["embedding_dimensions"])
    engine = engine_factory(model_id, dimensions)
    if engine is None or engine.model_id != model_id or engine.dimensions != dimensions:
        return None
    return engine


def open_reader(
    context: RuntimeContext, pack_dir: Path, engine_factory: EngineFactory
) -> PackReader:
    database_file = pack_dir / DATABASE_FILE
    with read_session(database_file) as (connection, vector_loaded):
        meta = read_meta(connection)
        int(meta["embedding_dimensions"])
        summary_from(connection)
    engine = _usable_engine(meta, engine_factory, vector_loaded=vector_loaded)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "pack_reader_opened",
        {"topic_slug": pack_dir.name, "vector_search": engine is not None},
    )
    return SqlitePackReader(context, database_file, engine)
