from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m04_embeddings.api import FakeEmbeddingEngine
from m10_acquisition_planner.contracts import AcquisitionPlan, DownloadLink
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    DestinationPolicy,
    ExtendedAccessPort,
    ExtendedFetchResult,
)
from m14_knowledge_store.api import open_pack_writer
from m14_knowledge_store.contracts import PackOpenRequest
from m15_pipeline.acquisition import AcquisitionJob, run_acquisition
from m15_pipeline.api import create_telegram_settings_manager
from m15_pipeline.build_flow import run_build
from m15_pipeline.contracts import (
    BuildCommand,
    BuildSettings,
    DoctorCommand,
    OperatorDecision,
    OperatorNotice,
    OperatorPrompt,
    PipelineEvent,
    ResumeCommand,
)
from m15_pipeline.demo.content import DEMO_THEMES, DEMO_TITLE, standard_sources
from m15_pipeline.demo.server import DemoFile, demo_url, serve_demo_files
from m15_pipeline.doctor import run_doctor
from m15_pipeline.events import EventEmitter
from m15_pipeline.extended import close_extended, production_extended
from m15_pipeline.resume_flow import StoredPack, run_resume
from m15_pipeline.selftest.checks_extended import _plan_item
from m15_pipeline.services import AcquisitionServices


class _SkipPrompt(OperatorPrompt):
    @override
    def ask(self, notice: OperatorNotice) -> OperatorDecision:
        _ = notice
        return OperatorDecision(action="skip")


class _ClosableFakePort(ExtendedAccessPort):
    def __init__(self) -> None:
        self.closed = 0

    @override
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        return ExtendedFetchResult(status="unavailable", detail=str(target.canonical_id))

    def close(self) -> None:
        self.closed += 1


@pytest.fixture
def runtime_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        yield context


def _write_telegram_config(context: RuntimeContext, *, enabled: bool) -> None:
    cfg = context.paths.extended_sources_config_file
    cfg.parent.mkdir(parents=True, exist_ok=True)
    flag = "true" if enabled else "false"
    cfg.write_text(
        (
            'schema_version: "1.0"\n'
            f"enabled: {flag}\n"
            "request_delay_seconds:\n"
            "  min: 3.0\n"
            "  max: 7.0\n"
            "health_check_timeout_seconds: 10\n"
            "human_handoff_timeout_seconds: 300\n"
            "sources:\n"
            "  telegram_docs:\n"
            f"    enabled: {flag}\n"
            '    adapter: "telegram_docs"\n'
            '    base_url: "tg://docs_bot"\n'
            "    fallback_urls: []\n"
            "    supported_identifiers:\n"
            '      - "doi"\n'
            '      - "isbn"\n'
            '      - "title"\n'
            "    best_effort: true\n"
        ),
        encoding="utf-8",
    )


def test_doctor_passes_without_chromium_when_telegram_docs_enabled(
    runtime_context: RuntimeContext,
) -> None:
    _write_telegram_config(runtime_context, enabled=True)
    report = run_doctor(runtime_context, DoctorCommand())
    assert "browser" not in {check.name for check in report.checks}


def test_doctor_passes_when_telegram_docs_disabled(runtime_context: RuntimeContext) -> None:
    _write_telegram_config(runtime_context, enabled=False)
    report = run_doctor(runtime_context, DoctorCommand())
    assert "browser" not in {check.name for check in report.checks}


def test_build_flow_always_closes_extended_port_in_finally(
    runtime_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    port = _ClosableFakePort()
    monkeypatch.setattr(
        "m15_pipeline.build_flow.production_engine", lambda *_: FakeEmbeddingEngine()
    )
    monkeypatch.setattr("m15_pipeline.build_flow.production_extended", lambda *_: port)

    def _fail_plan(*_args: object, **_kwargs: object) -> object:
        msg = "boom during planning"
        raise RuntimeError(msg)

    monkeypatch.setattr("m15_pipeline.build_flow._plan_and_acquire", _fail_plan)
    events: list[PipelineEvent] = []
    emitter = EventEmitter(runtime_context, events.append)
    with pytest.raises(RuntimeError, match="boom during planning"):
        run_build(
            runtime_context,
            BuildCommand(prompt="test close guarantee"),
            emitter,
            _SkipPrompt(),
        )
    assert port.closed == 1


def test_resume_flow_always_closes_extended_port_in_finally(
    runtime_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    port = _ClosableFakePort()
    stored = StoredPack("Title", "hash", "fake-model", "full_auto")
    monkeypatch.setattr("m15_pipeline.resume_flow.pack_exists", lambda *_: True)
    monkeypatch.setattr("m15_pipeline.resume_flow._stored_pack", lambda *_: stored)
    monkeypatch.setattr(
        "m15_pipeline.resume_flow.production_engine", lambda *_: FakeEmbeddingEngine()
    )
    monkeypatch.setattr("m15_pipeline.resume_flow.production_extended", lambda *_: port)

    def _fail_pack(*_args: object, **_kwargs: object) -> object:
        msg = "boom during resume"
        raise RuntimeError(msg)

    monkeypatch.setattr("m15_pipeline.resume_flow._run_pack", _fail_pack)
    events: list[PipelineEvent] = []
    emitter = EventEmitter(runtime_context, events.append)
    with pytest.raises(RuntimeError, match="boom during resume"):
        run_resume(runtime_context, ResumeCommand(topic_slug="some-pack"), emitter, _SkipPrompt())
    assert port.closed == 1


def _signed_out_plan(port_num: int) -> AcquisitionPlan:
    items = (
        _plan_item(1, "Paywalled Paper", ()),
        _plan_item(
            2,
            DEMO_TITLE,
            (DownloadLink(url=demo_url(port_num, "good.pdf"), channel="open_link"),),
        ),
    )
    return AcquisitionPlan(
        plan_version=1,
        topic_slug="signed-out-tg",
        canonical_title=DEMO_TITLE,
        core_themes=DEMO_THEMES,
        source_budget=2,
        reserve_budget=0,
        deduplicated_removed_count=0,
        ranking_mode="embedding_only",
        items=items,
    )


def _run_signed_out_pack(
    runtime_context: RuntimeContext,
    port: ExtendedAccessPort,
    emitter: EventEmitter,
    port_num: int,
) -> tuple[str, int]:
    engine = FakeEmbeddingEngine()
    req = PackOpenRequest(
        topic_slug="signed-out-tg",
        canonical_title=DEMO_TITLE,
        brief_hash="signed-out-tg-hash",
        execution_mode="full_auto",
    )
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0", allowed_loopback_ports=(port_num,))
    services = AcquisitionServices(engine=engine, extended=port, policy=policy)
    with open_pack_writer(runtime_context, req, engine) as writer:
        job = AcquisitionJob(
            _signed_out_plan(port_num),
            writer,
            services,
            emitter,
            BuildSettings(),
            retry_deferred=False,
        )
        summary = run_acquisition(runtime_context, job)
    return (summary.status, summary.sources_committed)


def test_signed_out_telegram_returns_skipped_unconfigured_in_real_pipeline(
    runtime_context: RuntimeContext,
) -> None:
    _write_telegram_config(runtime_context, enabled=True)
    assert create_telegram_settings_manager(runtime_context).get_state().status == "not_configured"
    events: list[PipelineEvent] = []
    emitter = EventEmitter(runtime_context, events.append)
    port = production_extended(runtime_context, emitter, _SkipPrompt(), "full_auto")
    pdf = DemoFile(body=standard_sources()[0].file_bytes(), content_type="application/pdf")
    try:
        with serve_demo_files({"good.pdf": pdf}) as port_num:
            outcome = _run_signed_out_pack(runtime_context, port, emitter, port_num)
    finally:
        close_extended(port)
    assert outcome == ("completed", 1)
    logs = "\n".join(
        p.read_text(encoding="utf-8")
        for p in runtime_context.paths.app_runtime_logs_dir.rglob("*.jsonl")
    )
    assert '"status": "skipped_unconfigured"' in logs
