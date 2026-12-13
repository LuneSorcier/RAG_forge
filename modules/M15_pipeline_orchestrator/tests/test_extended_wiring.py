from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import (
    Cancelled,
    CanonicalSourceId,
    ConfigInvalid,
    RuntimeOpenRequest,
)
from m04_embeddings.api import FakeEmbeddingEngine
from m11_staging_guard.api import NoExtendedAccess
from m11_staging_guard.contracts import ExtendedAccessPort
from m12_extended_access.contracts import (
    ENDPOINT_WARNING,
    EndpointHealthReport,
    HandoffNotice,
    InstallReport,
)
from m15_pipeline.build_flow import run_build
from m15_pipeline.contracts import (
    BuildCommand,
    DoctorCommand,
    HandoffRequested,
    OperatorDecision,
    OperatorNotice,
    OperatorPrompt,
    PipelineEvent,
    ResumeCommand,
    WarningRaised,
)
from m15_pipeline.doctor import _browser_check, run_doctor
from m15_pipeline.events import EventEmitter
from m15_pipeline.extended import OperatorBridge, production_extended
from m15_pipeline.resume_flow import StoredPack, run_resume


def _ignore_event(event: PipelineEvent) -> None:
    _ = event


class SkipPrompt(OperatorPrompt):
    def __init__(self) -> None:
        self.notices: list[OperatorNotice] = []

    @override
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


def _bridge_decision(context: RuntimeContext, action: str) -> str:
    class FixedPrompt(OperatorPrompt):
        @override
        def ask(self, notice: OperatorNotice) -> OperatorDecision:
            _ = notice
            return OperatorDecision.model_validate({"action": action})

    bridge = OperatorBridge(EventEmitter(context, _ignore_event), FixedPrompt())
    notice = HandoffNotice(
        handoff_id="h-2",
        canonical_id=CanonicalSourceId("doi:10.1/y"),
        title="Gated",
        page_url="http://127.0.0.1:1/signin",
        instruction="Sign in",
        timeout_seconds=5,
    )
    return bridge.request(notice).action


@pytest.mark.parametrize("action", ["done", "skip", "timed_out"])
def test_operator_bridge_passes_every_decision_through(
    context: RuntimeContext, action: str
) -> None:
    assert _bridge_decision(context, action) == action


def test_configured_extended_access_emits_warnings_and_passes_reports(
    context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    reports = (
        EndpointHealthReport(
            source_name="a", status="degraded_unavailable", warning_message=ENDPOINT_WARNING
        ),
        EndpointHealthReport(source_name="b", status="healthy"),
    )
    received: list[object] = []
    sentinel = NoExtendedAccess()

    def _build(*args: object) -> ExtendedAccessPort:
        received.append(args[3])
        return sentinel

    monkeypatch.setattr("m15_pipeline.extended.is_configured", lambda _: True)
    monkeypatch.setattr("m15_pipeline.extended.check_endpoints", lambda _: reports)
    monkeypatch.setattr("m15_pipeline.extended.build_extended_access", _build)
    events: list[PipelineEvent] = []
    port = production_extended(
        context, EventEmitter(context, events.append), SkipPrompt(), "full_auto"
    )
    assert port is sentinel
    assert received == [reports]
    assert [e.message for e in events if isinstance(e, WarningRaised)] == [ENDPOINT_WARNING]


def _raise_invalid(_: RuntimeContext) -> bool:
    raise ConfigInvalid("sources", "base_url", "malformed")


def test_invalid_extended_config_warns_and_degrades(
    context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("m15_pipeline.extended.is_configured", _raise_invalid)
    events: list[PipelineEvent] = []
    port = production_extended(
        context, EventEmitter(context, events.append), SkipPrompt(), "full_auto"
    )
    assert isinstance(port, NoExtendedAccess)
    messages = [e.message for e in events if isinstance(e, WarningRaised)]
    assert len(messages) == 1
    assert messages[0].startswith(ENDPOINT_WARNING)


def _cancel_extended(*args: object) -> ExtendedAccessPort:
    _ = args
    raise Cancelled


def test_cancel_during_extended_startup_cancels_build(
    context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "m15_pipeline.build_flow.production_engine", lambda *_: FakeEmbeddingEngine()
    )
    monkeypatch.setattr("m15_pipeline.build_flow.production_extended", _cancel_extended)
    emitter = EventEmitter(context, _ignore_event)
    summary = run_build(
        context, BuildCommand(prompt="retrieval augmented generation"), emitter, SkipPrompt()
    )
    assert summary.status == "cancelled"


def test_cancel_during_extended_startup_cancels_resume(
    context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = StoredPack("Title", "hash", "fake-model", "full_auto")
    monkeypatch.setattr("m15_pipeline.resume_flow.pack_exists", lambda *_: True)
    monkeypatch.setattr("m15_pipeline.resume_flow._stored_pack", lambda *_: stored)
    monkeypatch.setattr(
        "m15_pipeline.resume_flow.production_engine", lambda *_: FakeEmbeddingEngine()
    )
    monkeypatch.setattr("m15_pipeline.resume_flow.production_extended", _cancel_extended)
    emitter = EventEmitter(context, _ignore_event)
    summary = run_resume(context, ResumeCommand(topic_slug="some-pack"), emitter, SkipPrompt())
    assert summary.status == "cancelled"


class _Provision:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.installs = 0
        self.configured_calls = 0
        self.state: bool | Exception = True
        self.install_error: OSError | None = None
        monkeypatch.setattr("m15_pipeline.doctor.is_configured", self._configured)
        monkeypatch.setattr("m15_pipeline.doctor.install_browser", self._install)
        monkeypatch.setattr("m15_pipeline.doctor.fetch_model", lambda _: None)
        monkeypatch.setattr("m15_pipeline.doctor.fetch_ocr_models", self._ocr)

    def _configured(self, _: RuntimeContext) -> bool:
        self.configured_calls += 1
        if isinstance(self.state, Exception):
            raise self.state
        return self.state

    def _install(self, _: RuntimeContext) -> InstallReport:
        self.installs += 1
        if self.install_error is not None:
            raise self.install_error
        return InstallReport(ok=True, detail="installed")

    def _ocr(self, *_: object) -> object:
        return type("Report", (), {"installed": ()})()


def test_provision_installs_browser_when_configured(
    context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = _Provision(monkeypatch)
    run_doctor(context, DoctorCommand(provision=True))
    assert probe.installs == 1
    assert probe.configured_calls == 1


def test_provision_skips_browser_when_unconfigured_and_asks_once(
    context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = _Provision(monkeypatch)
    probe.state = False
    report = run_doctor(context, DoctorCommand(provision=True))
    assert probe.installs == 0
    assert probe.configured_calls == 1
    assert "browser" not in {check.name for check in report.checks}


def test_provision_survives_browser_install_error(
    context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = _Provision(monkeypatch)
    probe.install_error = OSError("disk full")
    report = run_doctor(context, DoctorCommand(provision=True))
    assert probe.installs == 1
    assert len(report.checks) == 8


def test_doctor_survives_invalid_extended_config(
    context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = _Provision(monkeypatch)
    probe.state = ConfigInvalid("sources", "base_url", "bad")
    report = run_doctor(context, DoctorCommand(provision=True))
    browser = [check for check in report.checks if check.name == "browser"]
    assert probe.installs == 0
    assert probe.configured_calls == 1
    assert len(browser) == 1
    assert not browser[0].ok
    assert "config/extended_sources_config.yaml" in browser[0].detail


def test_browser_check_requires_completed_full_chromium(context: RuntimeContext) -> None:
    browsers = context.paths.browsers_dir
    assert not _browser_check(context).ok
    (browsers / "chromium_headless_shell-1255").mkdir(parents=True)
    assert not _browser_check(context).ok
    (browsers / "chromium-1255").mkdir()
    assert not _browser_check(context).ok
    (browsers / "chromium-1255" / "INSTALLATION_COMPLETE").write_text("", encoding="utf-8")
    assert _browser_check(context).ok
