from datetime import UTC, datetime, timedelta

import pytest

from m02_runtime.api import CancelToken, FakeClock, SystemClock
from m02_runtime.contracts import Cancelled, Clock


def test_fake_clock_advances_only_when_asked_to_sleep() -> None:
    start = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    clock: Clock = FakeClock(start)
    assert clock.now_utc() == start
    assert clock.monotonic() == 0.0
    clock.sleep(2.5)
    assert clock.now_utc() == start + timedelta(seconds=2.5)
    assert clock.monotonic() == 2.5


def test_fake_clock_refuses_negative_sleep() -> None:
    with pytest.raises(ValueError, match="negative"):
        FakeClock().sleep(-1.0)


def test_system_clock_reports_aware_utc_time() -> None:
    clock: Clock = SystemClock()
    now = clock.now_utc()
    assert now.tzinfo is UTC
    before = clock.monotonic()
    clock.sleep(0.0)
    assert clock.monotonic() >= before


def test_cancel_token_raises_after_cancel() -> None:
    token = CancelToken()
    assert not token.is_cancelled()
    token.raise_if_cancelled()
    token.cancel()
    assert token.is_cancelled()
    with pytest.raises(Cancelled, match="cancelled"):
        token.raise_if_cancelled()
