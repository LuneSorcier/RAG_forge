import threading
from typing import Literal, Protocol, override

from m02_runtime.api import RuntimeContext
from m15_pipeline.contracts import OperatorDecision, OperatorNotice, OperatorPrompt
from m17_web_ui.contracts import MODULE_ID, WebUiError

POLL_SECONDS: float = 0.1
REGISTRATION_WAIT_SECONDS: float = 5.0

type WebAction = Literal["done", "skip"]


class WaitObserver(Protocol):
    def wait_started(self) -> None: ...

    def wait_ended(self) -> None: ...


class PendingHandoff:
    def __init__(self) -> None:
        self.arrived = threading.Event()
        self.action: WebAction | None = None


class HandoffBroker:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._pending: dict[str, PendingHandoff] = {}

    def register(self, handoff_id: str) -> PendingHandoff:
        pending = PendingHandoff()
        with self._condition:
            self._pending[handoff_id] = pending
            self._condition.notify_all()
        return pending

    def release(self, handoff_id: str) -> None:
        with self._condition:
            self._pending.pop(handoff_id, None)

    def deliver(self, handoff_id: str, action: WebAction) -> None:
        with self._condition:
            self._condition.wait_for(
                lambda: handoff_id in self._pending, timeout=REGISTRATION_WAIT_SECONDS
            )
            pending = self._pending.get(handoff_id)
            if pending is None:
                raise WebUiError.unknown_handoff(handoff_id)
            pending.action = action
            pending.arrived.set()


class WebOperatorPrompt(OperatorPrompt):
    def __init__(
        self, context: RuntimeContext, broker: HandoffBroker, observer: WaitObserver
    ) -> None:
        self._context = context
        self._broker = broker
        self._observer = observer

    @override
    def ask(self, notice: OperatorNotice) -> OperatorDecision:
        logger = self._context.logger
        logger.event(MODULE_ID, "INFO", "handoff_waiting", {"handoff_id": notice.handoff_id})
        pending = self._broker.register(notice.handoff_id)
        self._observer.wait_started()
        try:
            decision = self._wait(pending, notice.timeout_seconds)
        finally:
            self._observer.wait_ended()
            self._broker.release(notice.handoff_id)
        logger.event(
            MODULE_ID,
            "INFO",
            "handoff_decided",
            {"handoff_id": notice.handoff_id, "action": decision.action},
        )
        return decision

    def _wait(self, pending: PendingHandoff, timeout_seconds: int) -> OperatorDecision:
        clock = self._context.clock
        deadline = clock.monotonic() + float(timeout_seconds)
        while clock.monotonic() < deadline and not self._context.cancel.is_cancelled():
            if pending.arrived.wait(POLL_SECONDS) and pending.action is not None:
                return OperatorDecision(action=pending.action)
        return OperatorDecision(action="timed_out")


class RefusingOperatorPrompt(OperatorPrompt):
    @override
    def ask(self, notice: OperatorNotice) -> OperatorDecision:
        _ = notice
        return OperatorDecision(action="timed_out")
