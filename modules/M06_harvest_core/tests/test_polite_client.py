import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import FakeClock, RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m06_harvest_core.contracts import (
    FixtureMode,
    HarvestSettings,
    ProviderHttpError,
    ProviderRateLimited,
    ProviderResponseInvalid,
)
from m06_harvest_core.fixture_store import fixture_key
from m06_harvest_core.polite_client import ClientParts, PoliteClient, build_user_agent
from m06_harvest_core.wire import OutgoingRequest, RecordedResponse, Wire


def harvest_settings() -> HarvestSettings:
    return HarvestSettings(
        per_host_min_interval_seconds=1.0, max_retries=3, retry_after_cap_seconds=5.0
    )


class ScriptedWire(Wire):
    def __init__(self, answers: list[RecordedResponse]) -> None:
        self._answers = answers
        self.requests: list[OutgoingRequest] = []

    @override
    def send(self, request: OutgoingRequest) -> RecordedResponse:
        self.requests.append(request)
        return self._answers.pop(0) if len(self._answers) > 1 else self._answers[0]


def ok_answer(body: str = '{"results": []}') -> RecordedResponse:
    return RecordedResponse(status=200, headers={"content-type": "application/json"}, body=body)


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def make_client(
    context: RuntimeContext, wire: Wire, clock: FakeClock, mode: FixtureMode | None = None
) -> PoliteClient:
    parts = ClientParts(
        settings=harvest_settings(),
        mode=mode or FixtureMode(kind="live"),
        clock=clock,
        wire=wire,
        logger=context.logger,
    )
    return PoliteClient(parts)


def test_user_agent_with_and_without_contact() -> None:
    assert build_user_agent("") == "RAG-Forge/1.0 (local research tool)"
    assert build_user_agent(" me@example.org ") == "RAG-Forge/1.0 (contact: me@example.org)"


def test_requests_to_one_host_are_spaced(context: RuntimeContext) -> None:
    clock = FakeClock()
    client = make_client(context, ScriptedWire([ok_answer()]), clock)
    client.get_json("https://a.example/x", {})
    client.get_json("https://a.example/y", {})
    client.get_json("https://b.example/z", {})
    assert clock.monotonic() == pytest.approx(1.0)


def test_retry_after_is_honoured_and_capped(context: RuntimeContext) -> None:
    clock = FakeClock()
    busy = RecordedResponse(status=503, headers={"Retry-After": "30"}, body="")
    wire = ScriptedWire([busy, ok_answer('{"done": true}')])
    client = make_client(context, wire, clock)
    assert client.get_json("https://a.example/x", {}) == {"done": True}
    assert len(wire.requests) == 2
    assert clock.monotonic() == pytest.approx(5.0)


def test_exhausted_retries_raise_rate_limited(context: RuntimeContext) -> None:
    wire = ScriptedWire([RecordedResponse(status=429, headers={"retry-after": "2"}, body="")])
    with pytest.raises(ProviderRateLimited):
        make_client(context, wire, FakeClock()).get_text("https://a.example/x", {})
    assert len(wire.requests) == 4


def test_other_error_status_raises_http_error(context: RuntimeContext) -> None:
    wire = ScriptedWire([RecordedResponse(status=404, headers={}, body="")])
    with pytest.raises(ProviderHttpError) as raised:
        make_client(context, wire, FakeClock()).get_text("https://a.example/x", {})
    assert raised.value.status_code == 404
    assert raised.value.url == "https://a.example/x"
    assert len(wire.requests) == 1


def test_damaged_json_raises_response_invalid(context: RuntimeContext) -> None:
    wire = ScriptedWire([ok_answer("{not json")])
    with pytest.raises(ProviderResponseInvalid):
        make_client(context, wire, FakeClock()).get_json("https://a.example/x", {})


def test_fixture_key_follows_the_spec() -> None:
    request = OutgoingRequest(method="GET", url="https://a.example/x", params={"b": "2", "a": "1"})
    text = 'GET\nhttps://a.example/x\n{"a":"1","b":"2"}'
    assert fixture_key(request) == hashlib.sha256(text.encode()).hexdigest()[:16]


def test_record_then_replay_hides_secret_params(context: RuntimeContext, tmp_path: Path) -> None:
    directory = tmp_path / "fixtures" / "provider"
    wire = ScriptedWire([ok_answer('{"value": 1}')])
    recorder = make_client(
        context, wire, FakeClock(), FixtureMode(kind="record", directory=directory)
    )
    secret = {"key": "very-secret-value-123"}
    assert recorder.get_json("https://a.example/x", {"q": "t"}, secret_params=secret) == {
        "value": 1
    }
    assert wire.requests[0].secret_params == secret
    files = list(directory.glob("*.json"))
    expected_key = fixture_key(
        OutgoingRequest(method="GET", url="https://a.example/x", params={"q": "t"})
    )
    assert [path.name for path in files] == [f"{expected_key}.json"]
    stored = json.loads(files[0].read_text(encoding="utf-8"))
    assert set(stored) == {"status", "headers", "body"}
    assert "very-secret-value-123" not in files[0].read_text(encoding="utf-8")
    replay_wire = ScriptedWire([ok_answer()])
    replayer = make_client(
        context, replay_wire, FakeClock(), FixtureMode(kind="replay", directory=directory)
    )
    assert replayer.get_json("https://a.example/x", {"q": "t"}, secret_params=secret) == {
        "value": 1
    }
    assert replay_wire.requests == []


def test_replay_without_fixture_raises_response_invalid(
    context: RuntimeContext, tmp_path: Path
) -> None:
    mode = FixtureMode(kind="replay", directory=tmp_path / "empty")
    client = make_client(context, ScriptedWire([ok_answer()]), FakeClock(), mode)
    with pytest.raises(ProviderResponseInvalid):
        client.post_json("https://a.example/search", {"query": "x"})


def test_post_form_sends_form_fields(context: RuntimeContext) -> None:
    wire = ScriptedWire([ok_answer('{"token": "abc"}')])
    client = make_client(context, wire, FakeClock())
    assert client.post_form("https://a.example/token", {"grant": "x"}) == {"token": "abc"}
    assert wire.requests[0].form == {"grant": "x"}
    assert wire.requests[0].method == "POST"
