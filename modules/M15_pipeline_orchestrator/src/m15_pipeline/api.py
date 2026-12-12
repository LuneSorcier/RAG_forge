from m02_runtime.api import RuntimeContext
from m15_pipeline.cli import run_cli
from m15_pipeline.contracts import EventSink, OperatorPrompt, PipelineCommand, PipelineResult
from m15_pipeline.dispatch import dispatch_command

__all__ = ("main", "run_command")


def run_command(
    context: RuntimeContext, command: PipelineCommand, sink: EventSink, prompt: OperatorPrompt
) -> PipelineResult:
    return dispatch_command(context, command, sink, prompt)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
