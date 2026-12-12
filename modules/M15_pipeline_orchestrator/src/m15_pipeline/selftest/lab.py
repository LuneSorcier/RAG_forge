from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from pydantic import BaseModel, Field

from m02_runtime.api import RuntimeContext
from m15_pipeline.contracts import (
    BuildSummary,
    OperatorDecision,
    OperatorNotice,
    OperatorPrompt,
    PipelineCommand,
    PipelineEvent,
    PipelineResult,
    SourceFinished,
    SourceStarted,
)
from m15_pipeline.dispatch import dispatch_command

type EventHook = Callable[[PipelineEvent, RuntimeContext], None]


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Check text without the [PASS] prefix, in golden order")
    passed: bool = Field(description="True when the observed behaviour matched the expectation")
    expected: str | None = Field(default=None, description="What a passing run shows")
    actual: str | None = Field(default=None, description="What this run showed")


def verdict(sentence: str, expected: str, actual: str) -> SelfTestCheck:
    return SelfTestCheck(
        sentence=sentence, passed=expected == actual, expected=expected, actual=actual
    )


class ScriptedPrompt(OperatorPrompt):
    def __init__(self, action: str = "done") -> None:
        self._action = action
        self.notices: list[OperatorNotice] = []

    @override
    def ask(self, notice: OperatorNotice) -> OperatorDecision:
        self.notices.append(notice)
        return OperatorDecision.model_validate({"action": self._action})


@dataclass(frozen=True)
class RunRecord:
    result: PipelineResult
    events: tuple[PipelineEvent, ...]

    @property
    def summary(self) -> BuildSummary:
        if not isinstance(self.result, BuildSummary):
            message = f"expected a build summary, got {type(self.result).__name__}"
            raise TypeError(message)
        return self.result

    def started(self) -> tuple[SourceStarted, ...]:
        return tuple(event for event in self.events if isinstance(event, SourceStarted))

    def finished(self) -> tuple[SourceFinished, ...]:
        return tuple(event for event in self.events if isinstance(event, SourceFinished))

    def committed_numbers(self) -> tuple[int, ...]:
        return tuple(event.number for event in self.finished() if event.outcome == "committed")


class EventRecorder:
    def __init__(self, job: RuntimeContext, hook: EventHook | None) -> None:
        self._job = job
        self._hook = hook
        self.events: list[PipelineEvent] = []

    def __call__(self, event: PipelineEvent) -> None:
        self.events.append(event)
        if self._hook is not None:
            self._hook(event, self._job)


class PipelineLab:
    def __init__(self, context: RuntimeContext) -> None:
        self.context = context

    def run(
        self,
        command: PipelineCommand,
        hook: EventHook | None = None,
        prompt: OperatorPrompt | None = None,
    ) -> RunRecord:
        job = self.context.for_job("selftest")
        recorder = EventRecorder(job, hook)
        result = dispatch_command(job, command, recorder, prompt or ScriptedPrompt())
        return RunRecord(result=result, events=tuple(recorder.events))

    def staging_file_count(self) -> int:
        staging_dir = self.context.paths.staging_dir
        if not staging_dir.is_dir():
            return 0
        return sum(1 for entry in staging_dir.iterdir() if entry.is_file())
