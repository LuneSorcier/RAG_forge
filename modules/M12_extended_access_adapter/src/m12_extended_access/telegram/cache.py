import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import BaseModel, Field

from m12_extended_access.telegram.models import TelegramTargetKind

VAR_FOLDER: str = "var"
CACHE_DB_FILENAME: str = "telegram_cache.db"
CACHE_TTL_SECONDS: int = 604800
BUSY_TIMEOUT_MS: int = 5000
SCHEMA_SQL: tuple[str, ...] = (
    (
        "CREATE TABLE IF NOT EXISTS download_cache ("
        "normalized_identifier TEXT PRIMARY KEY, "
        "sha256 TEXT NOT NULL, "
        "file_path TEXT NOT NULL, "
        "ext TEXT NOT NULL, "
        "size_bytes INTEGER NOT NULL, "
        "cached_at INTEGER NOT NULL"
        ")"
    ),
    (
        "CREATE TABLE IF NOT EXISTS target_state ("
        "normalized_target TEXT PRIMARY KEY, "
        "target_kind TEXT NOT NULL, "
        "started_at INTEGER, "
        "last_error_at INTEGER"
        ")"
    ),
)


class CachedDownload(BaseModel, frozen=True, extra="forbid"):
    normalized_identifier: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    file_path: str = Field(min_length=1)
    ext: str = Field(min_length=1)
    size_bytes: int = Field(ge=0)
    cached_at: int = Field(ge=0)


class TargetState(BaseModel, frozen=True, extra="forbid"):
    normalized_target: str = Field(min_length=1)
    target_kind: TelegramTargetKind
    started_at: int | None = Field(default=None, ge=0)
    last_error_at: int | None = Field(default=None, ge=0)


def cache_db_path(repo_root: Path) -> Path:
    return repo_root.resolve() / VAR_FOLDER / CACHE_DB_FILENAME


def _current_timestamp(now: int | None) -> int:
    return int(time.time()) if now is None else now


def _cached_file_matches(file_path: str, expected_size: int) -> bool:
    candidate = Path(file_path)
    try:
        return candidate.is_file() and candidate.stat().st_size == expected_size
    except OSError:
        return False


class TelegramCache:
    def __init__(self, repo_root: Path, *, ttl_seconds: int = CACHE_TTL_SECONDS) -> None:
        self._db_path = cache_db_path(repo_root)
        self._ttl_seconds = ttl_seconds
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            for statement in SCHEMA_SQL:
                conn.execute(statement)

    @property
    def path(self) -> Path:
        return self._db_path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path, isolation_level=None, check_same_thread=False)
        try:
            conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
            conn.execute("PRAGMA journal_mode = DELETE")
            yield conn
        finally:
            conn.close()

    def table_names(self) -> frozenset[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        return frozenset(str(row[0]) for row in rows)

    def put_download(self, record: CachedDownload) -> None:
        with self._connect() as conn:
            conn.execute(
                (
                    "INSERT OR REPLACE INTO download_cache "
                    "(normalized_identifier, sha256, file_path, ext, size_bytes, cached_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)"
                ),
                (
                    record.normalized_identifier,
                    record.sha256,
                    record.file_path,
                    record.ext,
                    record.size_bytes,
                    record.cached_at,
                ),
            )

    def delete_download(self, normalized_identifier: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM download_cache WHERE normalized_identifier = ?",
                (normalized_identifier,),
            )

    def get_download(
        self,
        normalized_identifier: str,
        *,
        now: int | None = None,
    ) -> CachedDownload | None:
        with self._connect() as conn:
            row = conn.execute(
                (
                    "SELECT normalized_identifier, sha256, file_path, ext, size_bytes, cached_at "
                    "FROM download_cache WHERE normalized_identifier = ?"
                ),
                (normalized_identifier,),
            ).fetchone()
        if row is None:
            return None
        record = CachedDownload(
            normalized_identifier=str(row[0]),
            sha256=str(row[1]),
            file_path=str(row[2]),
            ext=str(row[3]),
            size_bytes=int(row[4]),
            cached_at=int(row[5]),
        )
        age = _current_timestamp(now) - record.cached_at
        if age > self._ttl_seconds or not _cached_file_matches(record.file_path, record.size_bytes):
            self.delete_download(normalized_identifier)
            return None
        return record

    def upsert_target_state(self, state: TargetState) -> None:
        with self._connect() as conn:
            conn.execute(
                (
                    "INSERT OR REPLACE INTO target_state "
                    "(normalized_target, target_kind, started_at, last_error_at) "
                    "VALUES (?, ?, ?, ?)"
                ),
                (
                    state.normalized_target,
                    state.target_kind,
                    state.started_at,
                    state.last_error_at,
                ),
            )

    def get_target_state(self, normalized_target: str) -> TargetState | None:
        with self._connect() as conn:
            row = conn.execute(
                (
                    "SELECT normalized_target, target_kind, started_at, last_error_at "
                    "FROM target_state WHERE normalized_target = ?"
                ),
                (normalized_target,),
            ).fetchone()
        if row is None:
            return None
        kind: TelegramTargetKind = "group" if str(row[1]) == "group" else "bot"
        return TargetState(
            normalized_target=str(row[0]),
            target_kind=kind,
            started_at=None if row[2] is None else int(row[2]),
            last_error_at=None if row[3] is None else int(row[3]),
        )

    def record_target_started(
        self,
        normalized_target: str,
        target_kind: TelegramTargetKind,
        *,
        now: int | None = None,
    ) -> TargetState:
        existing = self.get_target_state(normalized_target)
        state = TargetState(
            normalized_target=normalized_target,
            target_kind=target_kind,
            started_at=_current_timestamp(now),
            last_error_at=None if existing is None else existing.last_error_at,
        )
        self.upsert_target_state(state)
        return state

    def record_target_error(
        self,
        normalized_target: str,
        target_kind: TelegramTargetKind,
        *,
        now: int | None = None,
    ) -> TargetState:
        existing = self.get_target_state(normalized_target)
        state = TargetState(
            normalized_target=normalized_target,
            target_kind=target_kind,
            started_at=None if existing is None else existing.started_at,
            last_error_at=_current_timestamp(now),
        )
        self.upsert_target_state(state)
        return state
