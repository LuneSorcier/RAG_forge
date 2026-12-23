import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock, Timeout

from m12_extended_access.telegram.models import Retryable

VAR_FOLDER: str = "var"
LOCK_FILENAME: str = "telegram.lock"
LOCK_BUSY_MESSAGE: str = "Another Telegram session is already active for this workspace"


def lock_file_path(repo_root: Path) -> Path:
    return repo_root.resolve() / VAR_FOLDER / LOCK_FILENAME


class TelegramSessionLock:
    def __init__(self, repo_root: Path) -> None:
        self._lock_path = lock_file_path(repo_root)
        self._thread_lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self._lock_path

    @contextmanager
    def acquire(self) -> Iterator[None]:
        if not self._thread_lock.acquire(blocking=False):
            raise Retryable(LOCK_BUSY_MESSAGE)
        file_lock: FileLock | None = None
        try:
            self._lock_path.parent.mkdir(parents=True, exist_ok=True)
            candidate = FileLock(self._lock_path, timeout=0, thread_local=False)
            try:
                candidate.acquire(timeout=0)
            except Timeout as exc:
                raise Retryable(LOCK_BUSY_MESSAGE) from exc
            file_lock = candidate
            yield
        finally:
            if file_lock is not None:
                file_lock.release()
            self._thread_lock.release()
