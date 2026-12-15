from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m15_pipeline.contracts import (
    BuildCommand,
    BuildSummary,
    EventSink,
    OperatorPrompt,
    PipelineCommand,
    ResumeCommand,
    RunFinished,
)
from m17_web_ui import jobs
from m17_web_ui.app import assemble_app
from m17_web_ui.contracts import AUTH_HEADER_NAME

TEST_TOKEN: str = "pytest-m17-email-token"


@pytest.fixture
def m17_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="web", cache_root=cache_root)
    with open_runtime(request) as ctx:
        yield ctx


def _install_fake_run(monkeypatch: pytest.MonkeyPatch) -> list[PipelineCommand]:
    seen: list[PipelineCommand] = []

    def _fake_run(
        context: RuntimeContext,
        command: PipelineCommand,
        sink: EventSink,
        prompt: OperatorPrompt,
    ) -> BuildSummary:
        _ = prompt
        seen.append(command)
        summary = BuildSummary(
            run_id=context.run_id,
            job_id=context.job_id,
            topic_slug="topic",
            status="completed",
            knowledge_pack_relpath="knowledge-bases/topic",
            sources_planned=0,
            sources_committed=0,
            sources_rejected=0,
            sources_skipped_unavailable=0,
            sources_deferred_human=0,
            sources_failed=0,
            sources_skipped_already_committed=0,
            runtime_log_relpath="app-runtime-logs/log.jsonl",
        )
        event = RunFinished(
            run_id=context.run_id,
            job_id=context.job_id,
            staging_files_active=0,
            summary=summary,
        )
        sink(event)
        return summary

    monkeypatch.setattr(jobs, "run_command", _fake_run)
    return seen


def test_web_ui_assets_include_ephemeral_contact_email_field(m17_context: RuntimeContext) -> None:
    client = TestClient(assemble_app(m17_context, TEST_TOKEN), base_url="http://127.0.0.1:8765")
    html = client.get("/").text
    assert 'id="build-contact-email"' in html
    assert 'autocomplete="off"' in html
    build_js = client.get("/build.js").text
    assert "build-contact-email" in build_js
    assert "localStorage" not in build_js
    assert "sessionStorage" not in build_js
    css = client.get("/style.css").text
    assert 'input[type="email"]' in css


def test_web_api_validates_and_redacts_contact_email_without_persisting(
    m17_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _install_fake_run(monkeypatch)
    client = TestClient(assemble_app(m17_context, TEST_TOKEN), base_url="http://127.0.0.1:8765")

    bad = client.post(
        "/api/builds",
        json={"prompt": "Topic", "contact_email": "bad-probe-email"},
        headers={AUTH_HEADER_NAME: TEST_TOKEN},
    )
    assert bad.status_code == 422
    assert "bad-probe-email" not in bad.text

    good = client.post(
        "/api/builds",
        json={"prompt": "Topic", "demo": "standard", "contact_email": "web@example.org"},
        headers={AUTH_HEADER_NAME: TEST_TOKEN},
    )
    assert good.status_code == 200
    assert client.get(good.json()["events_url"], params={"token": TEST_TOKEN}).status_code == 200

    resumed = client.post(
        "/api/builds/demo-topic/resume",
        json={"execution_mode": None, "contact_email": "   "},
        headers={AUTH_HEADER_NAME: TEST_TOKEN},
    )
    assert resumed.status_code == 200
    assert client.get(resumed.json()["events_url"], params={"token": TEST_TOKEN}).status_code == 200

    assert isinstance(seen[0], BuildCommand)
    assert seen[0].contact_email is not None
    assert seen[0].contact_email.get_secret_value() == "web@example.org"
    assert isinstance(seen[1], ResumeCommand)
    assert seen[1].contact_email is None
    assert not m17_context.paths.runtime_config_file.exists()
    assert "web@example.org" not in m17_context.logger.redact_text("web@example.org")
