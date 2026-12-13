import io
import sys
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RunId, RuntimeOpenRequest
from m15_pipeline.contracts import (
    BuildSummary,
    EventSink,
    OperatorPrompt,
    PipelineCommand,
    SetupResult,
    WarningRaised,
)
from m16_cli import api
from m16_cli.runner import CliRuntimeOptions, execute_cli
from m16_cli.terminal import FakeTerminal


def _run_public(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, argv: list[str]
) -> tuple[int, str]:
    monkeypatch.chdir(tmp_path)
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    code = api.run_cli(argv)
    return (code, out.getvalue())


def test_public_cli_demo_build_review_confirm_query_inspect_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "config").mkdir()
    code, text = _run_public(tmp_path, monkeypatch, ["build", "--demo", "standard"])
    assert code == 0
    assert text.strip().splitlines()[-1] == "status: completed"

    code_rev, text_rev = _run_public(
        tmp_path,
        monkeypatch,
        ["build", "--demo", "standard", "--mode", "review_plan", "--prompt", "Demo Review"],
    )
    assert code_rev == 0
    assert text_rev.strip().splitlines()[-1] == "status: paused_for_review"
    assert "6. [reserve]" in text_rev

    code_conf, text_conf = _run_public(
        tmp_path, monkeypatch, ["confirm", "demo-demo-review", "--uncheck", "2,5"]
    )
    assert code_conf == 0
    assert text_conf.strip().splitlines()[-1] == "status: completed"

    code_q, text_q = _run_public(
        tmp_path, monkeypatch, ["query", "demo-offline-hybrid-rag", "hybrid search", "--top-k", "3"]
    )
    assert code_q == 0
    assert "page " in text_q
    assert text_q.strip().splitlines()[-1] == "status: completed"

    code_i, text_i = _run_public(tmp_path, monkeypatch, ["inspect", "demo-offline-hybrid-rag"])
    assert code_i == 0
    assert text_i.strip().splitlines()[-1] == "status: completed"

    code_r, text_r = _run_public(tmp_path, monkeypatch, ["resume", "demo-offline-hybrid-rag"])
    assert code_r == 0
    assert text_r.strip().splitlines()[-1] == "status: completed"


def test_public_cli_errors_and_help(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "config").mkdir()
    code_h, text_h = _run_public(tmp_path, monkeypatch, ["--help"])
    assert code_h == 0
    assert "rag-forge" in text_h
    assert not (tmp_path / "app-runtime-logs").exists()

    code_d, text_d = _run_public(
        tmp_path, monkeypatch, ["build", "--prompt", "Test", "--depth", "huge"]
    )
    assert code_d == 1
    assert "depth must be quick, standard, deep or mariana_deep" in text_d
    assert text_d.strip().splitlines()[-1] == "status: failed"

    code_l, text_l = _run_public(
        tmp_path, monkeypatch, ["build", "--prompt", "Test", "--languages", "xx"]
    )
    assert code_l == 1
    assert "unknown language code: xx" in text_l
    assert text_l.strip().splitlines()[-1] == "status: failed"

    code_m, text_m = _run_public(tmp_path, monkeypatch, ["query", "missing-pack", "hybrid"])
    assert code_m == 1
    assert text_m.strip().splitlines()[-1] == "status: failed"


def _sample_summary() -> BuildSummary:
    return BuildSummary(
        run_id=RunId("20261212T000000Z-cli-abcd"),
        job_id=None,
        topic_slug="demo-rag",
        status="completed",
        knowledge_pack_relpath="knowledge-bases/demo-rag",
        sources_planned=1,
        sources_committed=1,
        sources_rejected=0,
        sources_skipped_unavailable=0,
        sources_deferred_human=0,
        sources_failed=0,
        sources_skipped_already_committed=0,
        runtime_log_relpath="app-runtime-logs/log.jsonl",
    )


def test_execute_cli_warning_and_interrupt(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="cli")) as ctx:
        term_warn = FakeTerminal()

        def warn_runner(
            _ctx: RuntimeContext,
            _cmd: PipelineCommand,
            sink: EventSink,
            _prompt: OperatorPrompt,
        ) -> BuildSummary:
            sink(
                WarningRaised(
                    run_id=RunId("20261212T000000Z-cli-abcd"),
                    job_id=None,
                    staging_files_active=0,
                    message="mirror 404",
                )
            )
            return _sample_summary()

        code_w = execute_cli(
            ["inspect", "demo-rag"],
            CliRuntimeOptions(
                terminal=term_warn, repo_root=tmp_path, context=ctx, command_runner=warn_runner
            ),
        )
        assert code_w == 0
        assert "WARNING: mirror 404" in term_warn.output_lines


def test_execute_cli_interrupt_and_failed_setup(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="cli")) as ctx:
        term_int = FakeTerminal()

        def int_runner(
            _ctx: RuntimeContext,
            _cmd: PipelineCommand,
            _sink: EventSink,
            _prompt: OperatorPrompt,
        ) -> BuildSummary:
            raise KeyboardInterrupt

        code_int = execute_cli(
            ["inspect", "demo-rag"],
            CliRuntimeOptions(
                terminal=term_int, repo_root=tmp_path, context=ctx, command_runner=int_runner
            ),
        )
        assert code_int == 1
        assert term_int.output_lines[-1] == "status: cancelled"

        term_fail = FakeTerminal(lines=("ollama_local", "qwen2.5:14b"), secrets=("",))

        def fail_setup(
            _ctx: RuntimeContext,
            _cmd: PipelineCommand,
            _sink: EventSink,
            _prompt: OperatorPrompt,
        ) -> SetupResult:
            return SetupResult(saved=False, ai_service_reachable=False)

        code_fail = execute_cli(
            ["init"],
            CliRuntimeOptions(
                terminal=term_fail, repo_root=tmp_path, context=ctx, command_runner=fail_setup
            ),
        )
        assert code_fail == 1
        assert term_fail.output_lines[-1] == "status: failed"
