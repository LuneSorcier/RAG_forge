import getpass
import io
import threading

import pytest

from m02_runtime.api import FakeClock
from m15_pipeline.contracts import OperatorDecision, OperatorNotice
from m16_cli.handoff import TerminalOperatorPrompt
from m16_cli.terminal import ConsoleTerminal, FakeTerminal, system_terminal


def _notice(timeout_seconds: int = 10) -> OperatorNotice:
    return OperatorNotice(
        handoff_id="h-1",
        title="Sign-in Portal",
        page_url="http://127.0.0.1/login",
        instruction="Sign in then press Enter",
        timeout_seconds=timeout_seconds,
    )


def test_handoff_enter_skip_invalid_and_timeout() -> None:
    clock = FakeClock()
    terminal_enter = FakeTerminal(handoff_lines=("\n",))
    prompt_enter = TerminalOperatorPrompt(terminal_enter, clock)
    assert prompt_enter.ask(_notice()) == OperatorDecision(action="done")

    terminal_skip = FakeTerminal(handoff_lines=("maybe\n", "S\n"))
    prompt_skip = TerminalOperatorPrompt(terminal_skip, clock)
    assert prompt_skip.ask(_notice()) == OperatorDecision(action="skip")

    terminal_timeout = FakeTerminal(handoff_lines=(None,))
    prompt_timeout = TerminalOperatorPrompt(terminal_timeout, clock)
    assert prompt_timeout.ask(_notice()) == OperatorDecision(action="timed_out")

    terminal_eof = FakeTerminal(handoff_lines=("",))
    prompt_eof = TerminalOperatorPrompt(terminal_eof, clock)
    assert prompt_eof.ask(_notice()) == OperatorDecision(action="timed_out")


def test_console_terminal_enter_and_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    out = io.StringIO()
    clock = FakeClock()
    console_ok = ConsoleTerminal(io.StringIO("\n"), out, lambda _: "secret")
    assert TerminalOperatorPrompt(console_ok, clock).ask(_notice()) == OperatorDecision(
        action="done"
    )

    gate = threading.Event()
    blocking = io.StringIO("")

    def _slow_readline(_size: int | None = -1) -> str:
        gate.wait(timeout=5.0)
        return ""

    monkeypatch.setattr(blocking, "readline", _slow_readline)
    console_slow = ConsoleTerminal(blocking, out, lambda _: "secret")
    try:
        decision = TerminalOperatorPrompt(console_slow, clock).ask(_notice(timeout_seconds=1))
        assert decision == OperatorDecision(action="timed_out")
    finally:
        gate.set()


def test_system_terminal_uses_getpass(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[str] = []

    def fake_getpass(prompt_text: str) -> str:
        captured.append(prompt_text)
        return "sk-secret"

    monkeypatch.setattr(getpass, "getpass", fake_getpass)
    terminal = system_terminal()
    assert terminal.read_secret("API key: ") == "sk-secret"
    assert captured == ["API key: "]
