import getpass
import queue
import sys
import threading
from collections.abc import Sequence
from typing import TextIO, override

from m16_cli.contracts import CliTerminal, SecretReader


class ConsoleTerminal(CliTerminal):
    def __init__(self, stdin: TextIO, stdout: TextIO, secret_reader: SecretReader) -> None:
        self._stdin = stdin
        self._stdout = stdout
        self._secret_reader = secret_reader

    @override
    def write_line(self, text: str) -> None:
        self._stdout.write(f"{text}\n")
        self._stdout.flush()

    @override
    def read_line(self, prompt_text: str) -> str:
        self._stdout.write(prompt_text)
        self._stdout.flush()
        return self._stdin.readline()

    @override
    def read_secret(self, prompt_text: str) -> str:
        return self._secret_reader(prompt_text)

    @override
    def read_handoff_line(self, prompt_text: str, timeout_seconds: float) -> str | None:
        self._stdout.write(prompt_text)
        self._stdout.flush()
        inbox: queue.Queue[str] = queue.Queue(maxsize=1)

        def _reader() -> None:
            try:
                line = self._stdin.readline()
            except (OSError, ValueError):
                line = ""
            inbox.put(line)

        worker = threading.Thread(target=_reader, daemon=True)
        worker.start()
        try:
            return inbox.get(timeout=max(timeout_seconds, 0.0))
        except queue.Empty:
            return None


def system_terminal() -> ConsoleTerminal:
    return ConsoleTerminal(sys.stdin, sys.stdout, getpass.getpass)


class FakeTerminal(CliTerminal):
    def __init__(
        self,
        lines: Sequence[str] = (),
        secrets: Sequence[str] = (),
        handoff_lines: Sequence[str | None] = (),
    ) -> None:
        self._lines = list(lines)
        self._secrets = list(secrets)
        self._handoff_lines = list(handoff_lines)
        self.output_lines: list[str] = []
        self.prompts: list[str] = []

    @override
    def write_line(self, text: str) -> None:
        self.output_lines.append(text)

    @override
    def read_line(self, prompt_text: str) -> str:
        self.prompts.append(prompt_text)
        return self._lines.pop(0) if self._lines else ""

    @override
    def read_secret(self, prompt_text: str) -> str:
        self.prompts.append(prompt_text)
        return self._secrets.pop(0) if self._secrets else ""

    @override
    def read_handoff_line(self, prompt_text: str, timeout_seconds: float) -> str | None:
        _ = timeout_seconds
        self.prompts.append(prompt_text)
        return self._handoff_lines.pop(0) if self._handoff_lines else None
