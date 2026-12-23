from typing import override

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import ConfigInvalid, ExecutionMode
from m11_staging_guard.api import NoExtendedAccess
from m11_staging_guard.contracts import ExtendedAccessPort
from m12_extended_access.api import (
    build_extended_access,
    check_endpoints,
    close_extended_access,
    is_configured,
)
from m12_extended_access.contracts import (
    ENDPOINT_WARNING,
    HandoffDecision,
    HandoffNotice,
    OperatorHandoff,
)
from m15_pipeline.contracts import OperatorNotice, OperatorPrompt
from m15_pipeline.events import EventEmitter
from m15_pipeline.handoff import operator_gate


class OperatorBridge(OperatorHandoff):
    def __init__(self, emitter: EventEmitter, prompt: OperatorPrompt) -> None:
        self._ask = operator_gate(emitter, prompt)

    @override
    def request(self, notice: HandoffNotice) -> HandoffDecision:
        decision = self._ask(
            OperatorNotice(
                handoff_id=notice.handoff_id,
                title=notice.title,
                page_url=notice.page_url,
                instruction=notice.instruction,
                timeout_seconds=notice.timeout_seconds,
            )
        )
        return HandoffDecision(action=decision.action)


def close_extended(port: ExtendedAccessPort) -> None:
    close_extended_access(port)


def production_extended(
    context: RuntimeContext,
    emitter: EventEmitter,
    prompt: OperatorPrompt,
    execution_mode: ExecutionMode,
) -> ExtendedAccessPort:
    try:
        if not is_configured(context):
            return NoExtendedAccess()
        reports = check_endpoints(context)
        for report in reports:
            if report.warning_message is not None:
                emitter.warning(report.warning_message)
        return build_extended_access(
            context, OperatorBridge(emitter, prompt), execution_mode, reports
        )
    except ConfigInvalid as error:
        emitter.warning(f"{ENDPOINT_WARNING}: {error}")
        return NoExtendedAccess()
