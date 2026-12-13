from collections.abc import Iterator
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.api import NoExtendedAccess
from m12_extended_access.contracts import HandoffNotice
from m15_pipeline.contracts import (
    DoctorCommand,
    HandoffRequested,
    OperatorDecision,
    OperatorNotice,
    PipelineEvent,
)
from m15_pipeline.doctor import run_doctor
from m15_pipeline.events import EventEmitter
from m15_pipeline.extended import OperatorBridge, production_extended


def _ignore_event(event: PipelineEvent) -> None:
    _ = event


class SkipPrompt:
    def __init__(self) -> None:
        self.notices: list[OperatorNotice] = []

    def ask(self, notice: OperatorNotice) -> OperatorDecision:
        self.notices.append(notice)
        return OperatorDecision(action="skip")


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def test_operator_bridge_converts_notice_and_decision(context: RuntimeContext) -> None:
    events: list[PipelineEvent] = []
    prompt = SkipPrompt()
    bridge = OperatorBridge(EventEmitter(context, events.append), prompt)
    notice = HandoffNotice(
        handoff_id="h-1",
        canonical_id=CanonicalSourceId("doi:10.1/x"),
        title="Gated paper",
        page_url="http://127.0.0.1:1/signin",
        instruction="Sign in",
        timeout_seconds=30,
    )
    decision = bridge.request(notice)
    assert decision.action == "skip"
    assert [(item.handoff_id, item.timeout_seconds) for item in prompt.notices] == [("h-1", 30)]
    assert [type(event) for event in events] == [HandoffRequested]


def test_unconfigured_extended_access_is_never_called_again(
    context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _forbidden(_: RuntimeContext) -> object:
        raise AssertionError

    monkeypatch.setattr("m15_pipeline.extended.check_endpoints", _forbidden)
    monkeypatch.setattr("m15_pipeline.extended.build_extended_access", _forbidden)
    emitter = EventEmitter(context, _ignore_event)
    port = production_extended(context, emitter, SkipPrompt(), "full_auto")
    assert isinstance(port, NoExtendedAccess)


def test_doctor_lists_seven_requirements_when_unconfigured(context: RuntimeContext) -> None:
    names = {check.name for check in run_doctor(context, DoctorCommand()).checks}
    assert len(names) == 7
    assert "browser" not in names
