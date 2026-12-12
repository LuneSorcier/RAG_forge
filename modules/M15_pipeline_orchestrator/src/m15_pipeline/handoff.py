from m15_pipeline.contracts import OperatorDecision, OperatorNotice, OperatorPrompt
from m15_pipeline.demo.adapters import OperatorGate
from m15_pipeline.events import EventEmitter


def operator_gate(emitter: EventEmitter, prompt: OperatorPrompt) -> OperatorGate:
    def ask_operator(notice: OperatorNotice) -> OperatorDecision:
        emitter.handoff_requested(notice)
        return prompt.ask(notice)

    return ask_operator
