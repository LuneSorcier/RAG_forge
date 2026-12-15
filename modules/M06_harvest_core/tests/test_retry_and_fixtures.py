import json
from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import CancelToken, FakeClock, RuntimeContext, open_runtime
from m02_runtime.contracts import Cancelled, RuntimeOpenRequest
from m06_harvest_core.contracts import (
    FixtureMode,
    HarvestSettings,
    ProviderHttpError,
    ProviderRateLimited,
    ProviderResponseInvalid,
)
from m06_harvest_core.fixture_store import FixtureStore
from m06_harvest_core.polite_client import ClientParts, PoliteClient
from m06_harvest_core.wire import OutgoingRequest, RecordedResponse, Wire

URL = "https://a.example/x"


class ScriptedWire(Wire):
    def __init__(self, answers: list[RecordedResponse]) -> None:
        self._answers = answers
        self.requests: list[OutgoingRequest] = []

    @override
    def send(self, request: OutgoingRequest) -> RecordedResponse:
        self.requests.append(request)
        return self._answers.pop(0) if len(self._answers) > 1 else self._answers[0]


def ok_answer(body: str = '{"value": 1}') -> RecordedResponse:
    return RecordedResponse(status=200, headers={"content-type": "application/json"}, body=body)


def busy(retry_after: str | None, status: int = 503) -> RecordedResponse:
    headers = {} if retry_after is None else {"Retry-After": retry_after}
    return RecordedResponse(status=status, headers=headers, body="")


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def client_for(
    context: RuntimeContext,
    wire: Wire,
    clock: FakeClock,
    mode: FixtureMode | None = None,
    settings: HarvestSettings | None = None,
) -> PoliteClient:
    parts = ClientParts(
        settings=settings
        or HarvestSettings(per_host_min_interval_seconds=0.0, retry_after_cap_seconds=5.0),
        mode=mode or FixtureMode(kind="live"),
        clock=clock,
        wire=wire,
        logger=context.logger,
        cancel=context.cancel,
    )
    return PoliteClient(parts)


@pytest.mark.parametrize(
    ("retry_after", "expected_wait"),
    [
        ("Thu, 01 Jan 2026 00:00:03 GMT", 3.0),
        ("Thu, 01 Jan 2026 00:00:02 -0000", 2.0),
        ("Thu Jan  1 00:00:04 2026", 4.0),
        ("Wed, 31 Dec 2025 23:00:00 GMT", 0.0),
        ("Fri, 02 Jan 2026 00:00:00 GMT", 5.0),
        ("not a date", 0.0),
        (None, 2.0),
        ("-3", 0.0),
        ("NaN", 0.0),
        ("inf", 0.0),
        ("2.5", 2.5),
    ],
)
def test_retry_after_values(
    context: RuntimeContext, retry_after: str | None, expected_wait: float
) -> None:
    clock = FakeClock()
    wire = ScriptedWire([busy(retry_after), ok_answer()])
    assert client_for(context, wire, clock).get_json(URL, {}) == {"value": 1}
    assert len(wire.requests) == 2
    assert clock.monotonic() == pytest.approx(expected_wait)


def test_zero_retries_raise_at_once(context: RuntimeContext) -> None:
    wire = ScriptedWire([busy("1", 429)])
    settings = HarvestSettings(per_host_min_interval_seconds=0.0, max_retries=0)
    with pytest.raises(ProviderRateLimited):
        client_for(context, wire, FakeClock(), settings=settings).get_text(URL, {})
    assert len(wire.requests) == 1


def test_retry_wait_counts_toward_host_spacing(context: RuntimeContext) -> None:
    clock = FakeClock()
    wire = ScriptedWire([busy("0.4"), ok_answer()])
    settings = HarvestSettings(per_host_min_interval_seconds=1.0, retry_after_cap_seconds=5.0)
    client_for(context, wire, clock, settings=settings).get_json(URL, {})
    assert clock.monotonic() == pytest.approx(1.0)


def test_missing_retry_after_uses_exponential_backoff_and_cap(
    context: RuntimeContext,
) -> None:
    clock = FakeClock()
    wire = ScriptedWire([busy(None), busy(None), busy(None), ok_answer()])
    settings = HarvestSettings(
        per_host_min_interval_seconds=0.0,
        retry_after_cap_seconds=5.0,
        max_retries=3,
    )
    assert client_for(context, wire, clock, settings=settings).get_json(URL, {}) == {"value": 1}
    assert clock.monotonic() == pytest.approx(11.0)

    clock_uncapped = FakeClock()
    wire_uncapped = ScriptedWire([busy(None), busy(None), busy(None), ok_answer()])
    settings_uncapped = HarvestSettings(
        per_host_min_interval_seconds=0.0,
        retry_after_cap_seconds=60.0,
        max_retries=3,
    )
    assert client_for(context, wire_uncapped, clock_uncapped, settings=settings_uncapped).get_json(
        URL, {}
    ) == {"value": 1}
    assert clock_uncapped.monotonic() == pytest.approx(14.0)


def test_cancel_stops_client_before_sending(context: RuntimeContext) -> None:
    wire = ScriptedWire([ok_answer()])
    context.cancel.cancel()
    with pytest.raises(Cancelled):
        client_for(context, wire, FakeClock()).get_json(URL, {})
    assert wire.requests == []


def test_cancel_stops_retry_sleep(context: RuntimeContext) -> None:
    token = CancelToken()

    class CancellingWire(ScriptedWire):
        @override
        def send(self, request: OutgoingRequest) -> RecordedResponse:
            token.cancel()
            return super().send(request)

    wire = CancellingWire([busy("1")])
    parts = ClientParts(
        settings=HarvestSettings(per_host_min_interval_seconds=0.0),
        mode=FixtureMode(kind="live"),
        clock=FakeClock(),
        wire=wire,
        logger=context.logger,
        cancel=token,
    )
    with pytest.raises(Cancelled):
        PoliteClient(parts).get_json(URL, {})
    assert len(wire.requests) == 1


@pytest.mark.parametrize(
    "content",
    [
        "{damaged",
        "[]",
        '{"status": 200, "headers": {}, "body": 5}',
        '{"status": true, "headers": {}, "body": "{}"}',
        '{"status": "200", "headers": {}, "body": "{}"}',
        '{"status": 200, "headers": [], "body": "{}"}',
        '{"status": 200, "headers": {"a": 1}, "body": "{}"}',
        '{"status": 200, "body": "{}"}',
    ],
)
def test_damaged_fixture_raises_response_invalid(
    context: RuntimeContext, tmp_path: Path, content: str
) -> None:
    request = OutgoingRequest(method="GET", url=URL)
    store = FixtureStore(tmp_path / "fx")
    path = store.path_for(request)
    path.parent.mkdir(parents=True)
    path.write_text(content, encoding="utf-8")
    mode = FixtureMode(kind="replay", directory=tmp_path / "fx")
    client = client_for(context, ScriptedWire([ok_answer()]), FakeClock(), mode)
    with pytest.raises(ProviderResponseInvalid):
        client.get_text(URL, {})
    with pytest.raises(ProviderResponseInvalid):
        client.get_json(URL, {})


def test_record_without_directory_sends_nothing(context: RuntimeContext) -> None:
    wire = ScriptedWire([ok_answer()])
    client = client_for(context, wire, FakeClock(), FixtureMode(kind="record"))
    with pytest.raises(ProviderResponseInvalid):
        client.get_json(URL, {})
    assert wire.requests == []


def test_record_keeps_old_fixture_on_failure(context: RuntimeContext, tmp_path: Path) -> None:
    directory = tmp_path / "fx"
    mode = FixtureMode(kind="record", directory=directory)
    client_for(context, ScriptedWire([ok_answer()]), FakeClock(), mode).get_json(URL, {})
    stored = next(directory.glob("*.json")).read_text(encoding="utf-8")
    failing = ScriptedWire([RecordedResponse(status=500, headers={}, body="boom")])
    with pytest.raises(ProviderHttpError):
        client_for(context, failing, FakeClock(), mode).get_json(URL, {})
    assert next(directory.glob("*.json")).read_text(encoding="utf-8") == stored


def test_recording_omits_request_headers(context: RuntimeContext, tmp_path: Path) -> None:
    directory = tmp_path / "fx"
    mode = FixtureMode(kind="record", directory=directory)
    client = client_for(context, ScriptedWire([ok_answer()]), FakeClock(), mode)
    client.get_json(URL, {}, headers={"Authorization": "Bearer hidden-token-9"})
    text = next(directory.glob("*.json")).read_text(encoding="utf-8")
    assert "hidden-token-9" not in text
    assert set(json.loads(text)) == {"status", "headers", "body"}
