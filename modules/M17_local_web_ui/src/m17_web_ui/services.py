from dataclasses import dataclass

from pydantic import BaseModel

from m02_runtime.api import RuntimeContext, slugify
from m02_runtime.contracts import ConfigInvalid
from m15_pipeline.api import run_command
from m15_pipeline.contracts import (
    BuildCommand,
    OperatorPrompt,
    PackNotFoundError,
    PipelineCommand,
    PipelineEvent,
)
from m17_web_ui.contracts import WebUiError
from m17_web_ui.handoffs import HandoffBroker, RefusingOperatorPrompt
from m17_web_ui.jobs import JobRegistry

DEMO_SLUG_PREFIX: str = "demo-"


@dataclass(frozen=True)
class WebServices:
    context: RuntimeContext
    registry: JobRegistry
    broker: HandoffBroker
    token: str


def _discard_event(event: PipelineEvent) -> None:
    _ = event


def planned_slug(command: BuildCommand) -> str:
    slug = slugify(command.prompt.strip())
    return slug if command.demo == "none" else f"{DEMO_SLUG_PREFIX}{slug}"


def run_info[T: BaseModel](
    context: RuntimeContext, command: PipelineCommand, expected: type[T]
) -> T:
    prompt: OperatorPrompt = RefusingOperatorPrompt()
    try:
        result = run_command(context, command, _discard_event, prompt)
    except PackNotFoundError as error:
        raise WebUiError(404, str(error)) from error
    except ConfigInvalid as error:
        raise WebUiError(400, str(error)) from error
    if not isinstance(result, expected):
        raise WebUiError(500, "The pipeline returned an unexpected result")
    return result
