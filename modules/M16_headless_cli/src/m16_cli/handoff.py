from typing import override

from m02_runtime.api import RunLogger
from m02_runtime.contracts import Clock
from m15_pipeline.contracts import OperatorDecision, OperatorNotice, OperatorPrompt
from m16_cli.contracts import MODULE_ID, CliTerminal

HANDOFF_PROMPT_TEXT: str = "Press Enter when done, or 's' then Enter to skip: "


class TerminalOperatorPrompt(OperatorPrompt):
    def __init__(
        self,
        terminal: CliTerminal,
        clock: Clock,
        logger: RunLogger | None = None,
    ) -> None:
        self._terminal = terminal
        self._clock = clock
        self._logger = logger

    @override
    def ask(self, notice: OperatorNotice) -> OperatorDecision:
        self._terminal.write_line(f"OPERATOR ACTION REQUIRED: {notice.title}")
        self._terminal.write_line(f"Page: {notice.page_url}")
        self._terminal.write_line(f"Instruction: {notice.instruction}")
        if self._logger is not None:
            self._logger.event(
                MODULE_ID,
                "INFO",
                "handoff_prompt_shown",
                {"handoff_id": notice.handoff_id, "title": notice.title},
            )
        decision = self._wait_for_decision(notice.timeout_seconds)
        if self._logger is not None:
            self._logger.event(
                MODULE_ID,
                "INFO",
                "handoff_decision",
                {"handoff_id": notice.handoff_id, "action": decision.action},
            )
        return decision

    def _wait_for_decision(self, timeout_seconds: int) -> OperatorDecision:
        deadline = self._clock.monotonic() + float(timeout_seconds)
        while True:
            remaining = deadline - self._clock.monotonic()
            if remaining <= 0:
                return OperatorDecision(action="timed_out")
            raw = self._terminal.read_handoff_line(HANDOFF_PROMPT_TEXT, remaining)
            if raw is None or raw == "":
                return OperatorDecision(action="timed_out")
            cleaned = raw.strip().lower()
            if cleaned == "":
                return OperatorDecision(action="done")
            if cleaned == "s":
                return OperatorDecision(action="skip")
            self._terminal.write_line("Please press Enter when done, or 's' then Enter to skip.")
