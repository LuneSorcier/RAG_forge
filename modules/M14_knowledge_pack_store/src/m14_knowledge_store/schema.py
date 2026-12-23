import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

SOURCE_COLUMNS: tuple[str, ...] = (
    "canonical_id",
    "title",
    "authors",
    "publication_year",
    "doi",
    "isbn",
    "arxiv_id",
    "license_label",
    "source_kind",
    "language",
    "outcome",
    "reason_code",
    "acquisition_channel",
    "resolved_url",
    "sha256_hex",
    "byte_size",
    "verdict_code",
    "chunk_count",
    "corpus_file",
    "recorded_utc",
    "linked_documents",
)
CHUNK_COLUMNS: tuple[str, ...] = (
    "rowid",
    "chunk_id",
    "canonical_id",
    "chunk_index",
    "heading_path",
    "page_start",
    "page_end",
    "token_count",
    "text",
)
CREATE_SOURCES_SQL: str = (
    "CREATE TABLE IF NOT EXISTS sources(canonical_id TEXT PRIMARY KEY, "
    "title, authors, publication_year, doi, isbn, arxiv_id, license_label, "
    "source_kind, language, outcome, reason_code, acquisition_channel, "
    "resolved_url, sha256_hex, byte_size, verdict_code, chunk_count, "
    "corpus_file, recorded_utc, linked_documents)"
)
INSERT_SOURCE_SQL: str = (
    "INSERT OR REPLACE INTO sources(canonical_id, title, authors, "
    "publication_year, doi, isbn, arxiv_id, license_label, source_kind, "
    "language, outcome, reason_code, acquisition_channel, resolved_url, "
    "sha256_hex, byte_size, verdict_code, chunk_count, corpus_file, "
    "recorded_utc, linked_documents) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
SELECT_SOURCES_SQL: str = (
    "SELECT canonical_id, title, authors, publication_year, doi, isbn, "
    "arxiv_id, license_label, source_kind, language, outcome, reason_code, "
    "acquisition_channel, resolved_url, sha256_hex, byte_size, "
    "verdict_code, chunk_count, corpus_file, recorded_utc, linked_documents "
    "FROM sources ORDER BY recorded_utc, rowid"
)
SELECT_CHUNKS_SQL: str = (
    "SELECT rowid, chunk_id, canonical_id, chunk_index, heading_path, "
    "page_start, page_end, token_count, text FROM chunks ORDER BY rowid"
)
SELECT_ONE_CHUNK_SQL: str = (
    "SELECT rowid, chunk_id, canonical_id, chunk_index, heading_path, "
    "page_start, page_end, token_count, text FROM chunks WHERE rowid = ?"
)
BIBLIOGRAPHY_COLUMNS: tuple[str, ...] = (
    "canonical_id",
    "title",
    "authors",
    "publication_year",
    "source_kind",
    "isbn",
    "doi",
    "rationale",
    "status",
    "lookup_links",
)
CREATE_BIBLIOGRAPHY_SQL: str = (
    "CREATE TABLE IF NOT EXISTS canonical_bibliography(entry_order INTEGER PRIMARY KEY, "
    "canonical_id TEXT NOT NULL UNIQUE, title TEXT NOT NULL, authors TEXT NOT NULL, "
    "publication_year INTEGER, source_kind TEXT NOT NULL, isbn TEXT, doi TEXT, "
    "rationale TEXT NOT NULL, status TEXT NOT NULL, lookup_links TEXT NOT NULL)"
)
UPSERT_BIBLIOGRAPHY_SQL: str = (
    "INSERT INTO canonical_bibliography(canonical_id, title, authors, publication_year, "
    "source_kind, isbn, doi, rationale, status, lookup_links) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(canonical_id) DO UPDATE SET "
    "title = excluded.title, authors = excluded.authors, "
    "publication_year = excluded.publication_year, source_kind = excluded.source_kind, "
    "isbn = excluded.isbn, doi = excluded.doi, rationale = excluded.rationale, "
    "status = excluded.status, lookup_links = excluded.lookup_links"
)
SELECT_BIBLIOGRAPHY_SQL: str = (
    "SELECT canonical_id, title, authors, publication_year, source_kind, isbn, doi, "
    "rationale, status, lookup_links FROM canonical_bibliography ORDER BY entry_order"
)
MARK_INDEXED_SQL: str = (
    "UPDATE canonical_bibliography SET status = 'full_text_indexed' WHERE canonical_id = ? "
    "AND canonical_id IN (SELECT canonical_id FROM sources WHERE outcome = 'committed')"
)
MARK_NEEDED_SQL: str = (
    "UPDATE canonical_bibliography SET status = 'cataloged_full_text_needed' "
    "WHERE canonical_id = ? "
    "AND canonical_id IN (SELECT canonical_id FROM sources WHERE outcome <> 'committed')"
)
FTS_TOKENIZER: str = "unicode61 remove_diacritics 2 categories 'L* N* Co Mn Mc'"


def _table_statements(dimensions: int) -> tuple[str, ...]:
    return (
        "CREATE TABLE IF NOT EXISTS pack_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)",
        CREATE_SOURCES_SQL,
        "CREATE TABLE IF NOT EXISTS chunks(rowid INTEGER PRIMARY KEY, chunk_id TEXT UNIQUE, "
        "canonical_id TEXT NOT NULL, chunk_index INTEGER NOT NULL, heading_path TEXT NOT NULL, "
        "page_start INTEGER, page_end INTEGER, token_count INTEGER NOT NULL, text TEXT NOT NULL)",
        "CREATE INDEX IF NOT EXISTS chunks_by_source ON chunks(canonical_id)",
        "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(search_text, search_heading, "
        f'tokenize="{FTS_TOKENIZER}")',
        "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_vectors USING "
        f"vec0(embedding float[{int(dimensions)}] distance_metric=cosine)",
        "CREATE TABLE IF NOT EXISTS plan(id INTEGER PRIMARY KEY CHECK (id = 1), "
        "text TEXT NOT NULL)",
        "CREATE TABLE IF NOT EXISTS source_markdown(canonical_id TEXT PRIMARY KEY, text TEXT)",
        CREATE_BIBLIOGRAPHY_SQL,
    )


@contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield connection
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    connection.execute("COMMIT")


def create_schema(connection: sqlite3.Connection, dimensions: int, meta: Mapping[str, str]) -> None:
    with transaction(connection):
        for statement in _table_statements(dimensions):
            connection.execute(statement)
        write_meta(connection, meta)


def ensure_bibliography(connection: sqlite3.Connection) -> None:
    connection.execute(CREATE_BIBLIOGRAPHY_SQL)


def _has_table(connection: sqlite3.Connection, table_name: str) -> bool:
    row = connection.execute(
        "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = ?", (table_name,)
    ).fetchone()
    return bool(row[0])


def has_bibliography(connection: sqlite3.Connection) -> bool:
    return _has_table(connection, "canonical_bibliography")


def has_schema(connection: sqlite3.Connection) -> bool:
    return _has_table(connection, "pack_meta")


def read_meta(connection: sqlite3.Connection) -> dict[str, str]:
    rows = connection.execute("SELECT key, value FROM pack_meta").fetchall()
    return {str(key): str(value) for key, value in rows}


def write_meta(connection: sqlite3.Connection, values: Mapping[str, str]) -> None:
    connection.executemany(
        "INSERT INTO pack_meta(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        list(values.items()),
    )


def delete_meta(connection: sqlite3.Connection, key: str) -> None:
    connection.execute("DELETE FROM pack_meta WHERE key = ?", (key,))


def upsert_source(connection: sqlite3.Connection, values: Mapping[str, object]) -> None:
    connection.execute(INSERT_SOURCE_SQL, [values.get(name) for name in SOURCE_COLUMNS])
    sync_bibliography_status(connection, str(values["canonical_id"]))


def sync_bibliography_status(connection: sqlite3.Connection, canonical_id: str) -> None:
    connection.execute(MARK_INDEXED_SQL, (canonical_id,))
    connection.execute(MARK_NEEDED_SQL, (canonical_id,))


def upsert_bibliography_row(connection: sqlite3.Connection, values: Mapping[str, object]) -> None:
    connection.execute(UPSERT_BIBLIOGRAPHY_SQL, [values[name] for name in BIBLIOGRAPHY_COLUMNS])
    sync_bibliography_status(connection, str(values["canonical_id"]))


def bibliography_rows(connection: sqlite3.Connection) -> list[dict[str, object]]:
    cursor = connection.execute(SELECT_BIBLIOGRAPHY_SQL)
    return [dict(zip(BIBLIOGRAPHY_COLUMNS, row, strict=True)) for row in cursor]


def delete_source_content(connection: sqlite3.Connection, canonical_id: str) -> None:
    rowids = [
        int(row[0])
        for row in connection.execute(
            "SELECT rowid FROM chunks WHERE canonical_id = ?", (canonical_id,)
        )
    ]
    for rowid in rowids:
        connection.execute("DELETE FROM chunks_fts WHERE rowid = ?", (rowid,))
        connection.execute("DELETE FROM chunk_vectors WHERE rowid = ?", (rowid,))
    connection.execute("DELETE FROM chunks WHERE canonical_id = ?", (canonical_id,))
    connection.execute("DELETE FROM source_markdown WHERE canonical_id = ?", (canonical_id,))


def source_rows(connection: sqlite3.Connection) -> list[dict[str, object]]:
    cursor = connection.execute(SELECT_SOURCES_SQL)
    return [dict(zip(SOURCE_COLUMNS, row, strict=True)) for row in cursor]


def chunk_rows(connection: sqlite3.Connection) -> list[dict[str, object]]:
    cursor = connection.execute(SELECT_CHUNKS_SQL)
    return [dict(zip(CHUNK_COLUMNS, row, strict=True)) for row in cursor]


def chunk_rows_by_id(
    connection: sqlite3.Connection, rowids: list[int]
) -> dict[int, dict[str, object]]:
    found: dict[int, dict[str, object]] = {}
    for rowid in rowids:
        row = connection.execute(SELECT_ONE_CHUNK_SQL, (rowid,)).fetchone()
        if row is not None:
            found[rowid] = dict(zip(CHUNK_COLUMNS, row, strict=True))
    return found
