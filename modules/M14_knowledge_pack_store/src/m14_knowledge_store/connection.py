import sqlite3
from pathlib import Path

import sqlite_vec

from m14_knowledge_store.contracts import (
    VECTOR_UNAVAILABLE_MESSAGE,
    PackStoreUnavailable,
    SqliteCapabilities,
)

BUSY_TIMEOUT_MS: int = 5000
FTS5_PROBE_SQL: str = "CREATE VIRTUAL TABLE temp.fts5_probe USING fts5(probe_text)"


def _configure(connection: sqlite3.Connection) -> sqlite3.Connection:
    connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    return connection


def _load_vector_extension(connection: sqlite3.Connection) -> str | None:
    try:
        connection.enable_load_extension(True)
        try:
            sqlite_vec.load(connection)
        finally:
            connection.enable_load_extension(False)
    except (AttributeError, sqlite3.Error, OSError) as error:
        return f"{type(error).__name__}: {error}"
    return None


def _require_vector_extension(connection: sqlite3.Connection) -> None:
    if _load_vector_extension(connection) is not None:
        raise PackStoreUnavailable(VECTOR_UNAVAILABLE_MESSAGE)


def open_write_connection(database_file: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(database_file, isolation_level=None, check_same_thread=False)
    try:
        _configure(connection)
        _require_vector_extension(connection)
        connection.execute("PRAGMA journal_mode = DELETE")
    except BaseException:
        connection.close()
        raise
    return connection


def open_read_connection(database_file: Path) -> tuple[sqlite3.Connection, bool]:
    uri = f"{database_file.resolve().as_uri()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, isolation_level=None, check_same_thread=False)
    try:
        _configure(connection)
        vector_loaded = _load_vector_extension(connection) is None
    except BaseException:
        connection.close()
        raise
    return connection, vector_loaded


def _fts5_problem(connection: sqlite3.Connection) -> str | None:
    try:
        connection.execute(FTS5_PROBE_SQL)
    except sqlite3.Error as error:
        return f"fts5: {error}"
    return None


def probe_capabilities() -> SqliteCapabilities:
    connection = sqlite3.connect(":memory:", isolation_level=None)
    try:
        fts_problem = _fts5_problem(connection)
        vector_problem = _load_vector_extension(connection)
    finally:
        connection.close()
    problems = [text for text in (fts_problem, vector_problem) if text is not None]
    return SqliteCapabilities(
        fts5_available=fts_problem is None,
        vec_available=vector_problem is None,
        detail="; ".join(problems) if problems else None,
    )
