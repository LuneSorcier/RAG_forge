import json
import shutil
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m15_pipeline.contracts import (
    BuildSettings,
    BuildSummary,
    EventSink,
    OperatorPrompt,
    PipelineCommand,
    ProviderDiagnostic,
    RunFinished,
    SourceFinished,
    WarningRaised,
)
from m17_web_ui import jobs
from m17_web_ui.app import assemble_app
from m17_web_ui.contracts import AUTH_HEADER_NAME

TEST_TOKEN: str = "pytest-m17-health-token"
EXPECTED_DEFAULT_LANGS: tuple[str, ...] = ("en", "pt", "es", "fr", "de", "nl")


class _HtmlCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.presets: list[str] = []
        self.preset_labels: list[str] = []
        self._active_preset: bool = False
        self.inline_events: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        elem_id = attr_map.get("id")
        if elem_id:
            self.ids.add(elem_id)
        for key in attr_map:
            if key.startswith("on") or key == "style":
                self.inline_events.append(f"{tag}:{key}")
        preset = attr_map.get("data-lang-preset")
        if tag == "button" and preset:
            self.presets.append(preset)
            self._active_preset = True

    def handle_data(self, data: str) -> None:
        if self._active_preset and data.strip():
            self.preset_labels.append(data.strip())

    def handle_endtag(self, tag: str) -> None:
        if tag == "button":
            self._active_preset = False


@pytest.fixture
def m17_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="web", cache_root=cache_root)
    with open_runtime(request) as ctx:
        yield ctx


def _parse_sse_events(body: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    event_name = ""
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if line.startswith("event:"):
            event_name = line.removeprefix("event:").strip()
        elif line.startswith("data:"):
            payload = json.loads(line.removeprefix("data:").strip())
            events.append((event_name, payload))
    return events


def _sample_diagnostics() -> tuple[ProviderDiagnostic, ...]:
    return (
        ProviderDiagnostic(provider_name="openalex", status="ok", candidate_count=12, message=None),
        ProviderDiagnostic(
            provider_name="wikipedia",
            status="error",
            candidate_count=0,
            message="malformed query object",
        ),
        ProviderDiagnostic(
            provider_name="semantic_scholar",
            status="rate_limited",
            candidate_count=0,
            message="HTTP 429",
        ),
    )


def _diagnostic_summary(context: RuntimeContext) -> BuildSummary:
    return BuildSummary(
        run_id=context.run_id,
        job_id=context.job_id,
        topic_slug="diag-pack",
        status="partial_with_errors",
        knowledge_pack_relpath="knowledge-bases/diag-pack",
        sources_planned=1,
        sources_committed=0,
        sources_rejected=1,
        sources_skipped_unavailable=0,
        sources_deferred_human=0,
        sources_failed=0,
        sources_skipped_already_committed=0,
        runtime_log_relpath="app-runtime-logs/log.jsonl",
        ranking_mode="embedding_only",
        provider_diagnostics=_sample_diagnostics(),
    )


def _emit_diagnostic_run(
    context: RuntimeContext,
    command: PipelineCommand,
    sink: EventSink,
    prompt: OperatorPrompt,
) -> BuildSummary:
    _ = (command, prompt)
    sink(
        WarningRaised(
            run_id=context.run_id,
            job_id=context.job_id,
            staging_files_active=0,
            message="Ranking degraded to embedding_only.",
        )
    )
    sink(
        SourceFinished(
            run_id=context.run_id,
            job_id=context.job_id,
            staging_files_active=1,
            number=1,
            title="Off-topic paper",
            outcome="rejected",
            reason_code="REJECTED_OFF_TOPIC",
        )
    )
    summary = _diagnostic_summary(context)
    sink(
        RunFinished(
            run_id=context.run_id,
            job_id=context.job_id,
            staging_files_active=0,
            summary=summary,
        )
    )
    return summary


def test_build_defaults_api_exposes_default_selected_languages(tmp_path: Path) -> None:
    example_yaml = Path(__file__).resolve().parents[3] / "config" / "runtime_config.example.yaml"
    (tmp_path / "config").mkdir()
    shutil.copyfile(example_yaml, tmp_path / "config" / "runtime_config.yaml")
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="web", cache_root=cache_root)
    with open_runtime(request) as ctx:
        client = TestClient(assemble_app(ctx, TEST_TOKEN), base_url="http://127.0.0.1:8765")
        reply = client.get("/api/build-defaults", headers={AUTH_HEADER_NAME: TEST_TOKEN})
        assert reply.status_code == 200
        payload = reply.json()
        assert tuple(payload["default_selected_languages"]) == EXPECTED_DEFAULT_LANGS
        assert len(payload["search_languages"]) == 33
        write_section(ctx, "build", BuildSettings(default_selected_languages=("en", "de")))
        custom = client.get("/api/build-defaults", headers={AUTH_HEADER_NAME: TEST_TOKEN}).json()
        assert custom["default_selected_languages"] == ["en", "de"]


def test_sse_stream_delivers_diagnostics_warnings_and_reason_codes(
    m17_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(jobs, "run_command", _emit_diagnostic_run)
    client = TestClient(assemble_app(m17_context, TEST_TOKEN), base_url="http://127.0.0.1:8765")
    started = client.post(
        "/api/builds",
        json={"prompt": "Sociocracy", "search_languages": ["en", "pt"]},
        headers={AUTH_HEADER_NAME: TEST_TOKEN},
    )
    assert started.status_code == 200
    stream = client.get(started.json()["events_url"], params={"token": TEST_TOKEN})
    assert stream.status_code == 200
    parsed = _parse_sse_events(stream.text)
    assert [name for name, _ in parsed] == ["warning_raised", "source_finished", "run_finished"]
    assert parsed[1][1]["reason_code"] == "REJECTED_OFF_TOPIC"
    summary = parsed[2][1]["summary"]
    assert isinstance(summary, dict)
    assert summary["ranking_mode"] == "embedding_only"
    diags = summary["provider_diagnostics"]
    assert isinstance(diags, list)
    assert [item["provider_name"] for item in diags] == [
        "openalex",
        "wikipedia",
        "semantic_scholar",
    ]
    peaks = [
        raw
        for _, item in parsed
        if isinstance((raw := item["staging_files_active"]), int) and not isinstance(raw, bool)
    ]
    assert len(peaks) == len(parsed)
    assert max(peaks) <= 1
    assert peaks[-1] == 0


def test_index_html_and_css_expose_language_presets_warning_and_health_banner(
    m17_context: RuntimeContext,
) -> None:
    client = TestClient(assemble_app(m17_context, TEST_TOKEN), base_url="http://127.0.0.1:8765")
    collector = _HtmlCollector()
    collector.feed(client.get("/").text)
    assert collector.inline_events == []
    assert collector.preset_labels == ["Core 6", "Western/Academic", "Global 12", "All 33"]
    assert {
        "language-presets",
        "language-warning",
        "build-health-banner",
        "health-ranking-mode",
        "health-providers",
        "health-warnings",
    } <= collector.ids
    css = client.get("/style.css").text
    assert ".health-degraded" in css
    assert ".status-pill" in css
    assert ".warning-note" in css
