import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Self, override

from m02_runtime.contracts import Cancelled, Clock


class NegativeSleepError(ValueError):
    @classmethod
    def for_seconds(cls, seconds: float) -> Self:
        return cls(f"Cannot sleep a negative number of seconds: {seconds}")


class SystemClock(Clock):
    @override
    def now_utc(self) -> datetime:
        return datetime.now(tz=UTC)

    @override
    def monotonic(self) -> float:
        return time.monotonic()

    @override
    def sleep(self, seconds: float) -> None:
        time.sleep(max(seconds, 0.0))


class FakeClock(Clock):
    def __init__(self, start: datetime | None = None) -> None:
        self._start = start if start is not None else datetime(2026, 1, 1, tzinfo=UTC)
        self._elapsed_seconds = 0.0

    @override
    def now_utc(self) -> datetime:
        return self._start + timedelta(seconds=self._elapsed_seconds)

    @override
    def monotonic(self) -> float:
        return self._elapsed_seconds

    @override
    def sleep(self, seconds: float) -> None:
        if seconds < 0:
            raise NegativeSleepError.for_seconds(seconds)
        self._elapsed_seconds += seconds


class CancelToken:
    def __init__(self) -> None:
        self._cancelled = threading.Event()

    def cancel(self) -> None:
        self._cancelled.set()

    def is_cancelled(self) -> bool:
        return self._cancelled.is_set()

    def raise_if_cancelled(self) -> None:
        if self._cancelled.is_set():
            raise Cancelled
