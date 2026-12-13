import queue
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m15_pipeline.contracts import (
    BuildCommand,
    BuildSummary,
    OperatorNotice,
    OperatorPrompt,
    PipelineCommand,
    PipelineResult,
    RunFinished,
    WarningRaised,
)
from m17_web_ui import jobs
from m17_web_ui.contracts import WebUiError
from m17_web_ui.handoffs import HandoffBroker, WebOperatorPrompt
from m17_web_ui.jobs import BuildJob, JobRegistry, StreamEnd

TEST_KEY: str = "sk-M17-PYTEST-KEY-001"


@pytest.fixture
def web_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "secrets.env").write_text(
        f"RAG_FORGE_LLM_API_KEY={TEST_KEY}\n", encoding="utf-8"
    )
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="web", cache_root=cache_root)
    with open_runtime(request) as context:
        yield context


def _drain(job: BuildJob) -> list[object]:
    items: list[object] = []
    while True:
        item = job.stream.get(timeout=20)
        items.append(item)
        if isinstance(item, StreamEnd):
            return items


def test_worker_turns_any_error_into_a_failed_status(
    web_context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(
        context: RuntimeContext, command: PipelineCommand, sink: object, prompt: OperatorPrompt
    ) -> PipelineResult:
        _ = (context, command, sink, prompt)
        message = "boom"
        raise RuntimeError(message)

    monkeypatch.setattr(jobs, "run_command", explode)
    registry = JobRegistry(web_context, HandoffBroker())
    job = registry.start(BuildCommand(prompt="x"), "x")
    items = _drain(job)
    assert isinstance(items[0], WarningRaised)
    assert isinstance(items[-2], RunFinished)
    assert items[-2].summary.status == "failed"
    assert items[-1] == StreamEnd("failed")
    assert job.status == "failed"
    assert not job.is_active()


def test_unknown_job_and_unpaused_confirm_are_refused(web_context: RuntimeContext) -> None:
    registry = JobRegistry(web_context, HandoffBroker())
    with pytest.raises(WebUiError) as unknown:
        registry.get("build-missing")
    assert unknown.value.status_code == 404
    job = registry.start(BuildCommand(prompt="Offline Hybrid RAG", demo="standard"), "demo-x")
    _drain(job)
    with pytest.raises(WebUiError) as unpaused:
        registry.confirm(job.job_id, ())
    assert unpaused.value.status_code == 409


def test_second_build_is_refused_while_the_first_waits(
    web_context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    release: queue.Queue[bool] = queue.Queue()

    def wait_for_release(
        context: RuntimeContext, command: PipelineCommand, sink: object, prompt: OperatorPrompt
    ) -> PipelineResult:
        _ = (context, command, sink, prompt)
        release.get(timeout=20)
        message = "released"
        raise RuntimeError(message)

    monkeypatch.setattr(jobs, "run_command", wait_for_release)
    registry = JobRegistry(web_context, HandoffBroker())
    first = registry.start(BuildCommand(prompt="one"), "one")
    with pytest.raises(WebUiError) as busy:
        registry.start(BuildCommand(prompt="two"), "two")
    assert busy.value.status_code == 409
    assert busy.value.message == "A build is already running"
    release.put(item=True)
    _drain(first)
    assert registry.start(BuildCommand(prompt="three"), "three").status in {"running", "failed"}
    release.put(item=True)


def test_cancel_marks_the_job_context_cancelled(web_context: RuntimeContext) -> None:
    registry = JobRegistry(web_context, HandoffBroker())
    job = registry.start(BuildCommand(prompt="Offline Hybrid RAG", demo="standard"), "demo-x")
    registry.cancel(job.job_id)
    assert job.context.cancel.is_cancelled()
    _drain(job)


def test_prompt_returns_the_delivered_decision(web_context: RuntimeContext) -> None:
    broker = HandoffBroker()
    job = BuildJob(web_context.for_job("build"), "slug")
    prompt = WebOperatorPrompt(job.context, broker, job)
    notice = OperatorNotice(
        handoff_id="h-1",
        title="T",
        page_url="http://127.0.0.1/",
        instruction="Sign in",
        timeout_seconds=30,
    )
    answer = threading.Thread(target=lambda: broker.deliver("h-1", "skip"))
    answer.start()
    decision = prompt.ask(notice)
    answer.join()
    assert decision.action == "skip"
    assert job.status == "running"


def test_prompt_times_out_when_cancelled(web_context: RuntimeContext) -> None:
    job = BuildJob(web_context.for_job("build"), "slug")
    prompt = WebOperatorPrompt(job.context, HandoffBroker(), job)
    job.context.cancel.cancel()
    notice = OperatorNotice(
        handoff_id="h-2",
        title="T",
        page_url="http://127.0.0.1/",
        instruction="Sign in",
        timeout_seconds=30,
    )
    assert prompt.ask(notice).action == "timed_out"


def test_second_confirm_of_a_paused_job_is_refused(
    web_context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    def pause(
        context: RuntimeContext, command: PipelineCommand, sink: object, prompt: OperatorPrompt
    ) -> PipelineResult:
        _ = (command, sink, prompt)
        return BuildSummary(
            run_id=context.run_id,
            job_id=context.job_id,
            topic_slug="slug",
            status="paused_for_review",
            knowledge_pack_relpath="",
            sources_planned=0,
            sources_committed=0,
            sources_rejected=0,
            sources_skipped_unavailable=0,
            sources_deferred_human=0,
            sources_failed=0,
            sources_skipped_already_committed=0,
            runtime_log_relpath="",
        )

    monkeypatch.setattr(jobs, "run_command", pause)
    registry = JobRegistry(web_context, HandoffBroker())
    paused = registry.start(BuildCommand(prompt="x"), "slug")
    _drain(paused)
    assert paused.status == "paused_for_review"
    _drain(registry.confirm(paused.job_id, ()))
    with pytest.raises(WebUiError) as repeat:
        registry.confirm(paused.job_id, ())
    assert repeat.value.status_code == 409
