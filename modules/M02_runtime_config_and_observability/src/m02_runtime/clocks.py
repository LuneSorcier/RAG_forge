import math
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Self, override

from m02_runtime.contracts import Cancelled, Clock


class NegativeSleepError(ValueError):
    @classmethod
    def for_seconds(cls, seconds: float) -> Self:
        return cls(f"Cannot sleep a negative or non-finite number of seconds: {seconds}")


class NaiveStartError(ValueError):
    @classmethod
    def for_start(cls, start: datetime) -> Self:
        return cls(f"FakeClock needs a timezone-aware start, got {start.isoformat()}")


def _checked_seconds(seconds: float) -> float:
    if not math.isfinite(seconds) or seconds < 0:
        raise NegativeSleepError.for_seconds(seconds)
    return seconds


class SystemClock(Clock):
    @override
    def now_utc(self) -> datetime:
        return datetime.now(tz=UTC)

    @override
    def monotonic(self) -> float:
        return time.monotonic()

    @override
    def sleep(self, seconds: float) -> None:
        time.sleep(_checked_seconds(seconds))


class FakeClock(Clock):
    def __init__(self, start: datetime | None = None) -> None:
        if start is not None and start.utcoffset() is None:
            raise NaiveStartError.for_start(start)
        self._start = (
            start.astimezone(UTC) if start is not None else datetime(2026, 1, 1, tzinfo=UTC)
        )
        self._elapsed_seconds = 0.0

    @override
    def now_utc(self) -> datetime:
        return self._start + timedelta(seconds=self._elapsed_seconds)

    @override
    def monotonic(self) -> float:
        return self._elapsed_seconds

    @override
    def sleep(self, seconds: float) -> None:
        self._elapsed_seconds += _checked_seconds(seconds)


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
