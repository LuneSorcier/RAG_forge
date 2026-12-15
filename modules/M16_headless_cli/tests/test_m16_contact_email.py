from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext
from m15_pipeline.contracts import (
    BuildCommand,
    EventSink,
    OperatorPrompt,
    PipelineCommand,
    PipelineResult,
    ResumeCommand,
)
from m16_cli.contracts import CONTACT_EMAIL_ENV_VAR, CliUsageError, PipelineAction
from m16_cli.parser import parse_cli_args
from m16_cli.runner import CliRuntimeOptions, execute_cli


class _MemTerminal:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def write_line(self, text: str) -> None:
        self.lines.append(text)

    def read_line(self, prompt_text: str) -> str:
        _ = prompt_text
        return ""

    def read_secret(self, prompt_text: str) -> str:
        _ = prompt_text
        return ""

    def read_handoff_line(self, prompt_text: str, timeout_seconds: float) -> str | None:
        _ = (prompt_text, timeout_seconds)
        return None


def test_cli_parses_contact_email_flag_and_env_fallback() -> None:
    action = parse_cli_args(
        ["build", "--prompt", "Topic", "--contact-email", " user@example.org "],
        env={CONTACT_EMAIL_ENV_VAR: "env@example.org"},
    )
    assert isinstance(action, PipelineAction)
    assert isinstance(action.command, BuildCommand)
    assert action.command.contact_email is not None
    assert action.command.contact_email.get_secret_value() == "user@example.org"

    env_action = parse_cli_args(
        ["resume", "my-pack"],
        env={CONTACT_EMAIL_ENV_VAR: "env@example.org"},
    )
    assert isinstance(env_action, PipelineAction)
    assert isinstance(env_action.command, ResumeCommand)
    assert env_action.command.contact_email is not None
    assert env_action.command.contact_email.get_secret_value() == "env@example.org"

    cleared = parse_cli_args(
        ["build", "--prompt", "Topic", "--contact-email", ""],
        env={CONTACT_EMAIL_ENV_VAR: "env@example.org"},
    )
    assert isinstance(cleared, PipelineAction)
    assert isinstance(cleared.command, BuildCommand)
    assert cleared.command.contact_email is None


def test_cli_rejects_malformed_contact_email_without_echo() -> None:
    with pytest.raises(CliUsageError) as exc_info:
        parse_cli_args(["build", "--prompt", "Topic", "--contact-email", "bad-probe-email"], env={})
    assert "bad-probe-email" not in str(exc_info.value)


def test_cli_e2e_redacts_contact_email_and_does_not_persist(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    terminal = _MemTerminal()
    seen: list[PipelineCommand] = []

    def _runner(
        context: RuntimeContext,
        command: PipelineCommand,
        sink: EventSink,
        prompt: OperatorPrompt,
    ) -> PipelineResult:
        _ = (context, sink, prompt)
        seen.append(command)
        raise CliUsageError.missing_query()

    opts = CliRuntimeOptions(
        terminal=terminal,
        repo_root=tmp_path,
        cache_root=Path(__file__).resolve().parents[3] / ".runtime",
        command_runner=_runner,
    )
    code = execute_cli(["build", "--prompt", "Topic", "--contact-email", "cli@example.org"], opts)
    assert code == 1
    assert isinstance(seen[0], BuildCommand)
    assert seen[0].contact_email is not None
    assert not (tmp_path / "config" / "runtime_config.yaml").exists()
    logs = list((tmp_path / "app-runtime-logs").rglob("*.jsonl"))
    assert logs
    assert "cli@example.org" not in logs[0].read_text(encoding="utf-8")
