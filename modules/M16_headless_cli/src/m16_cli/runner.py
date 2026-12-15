from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime, redact_contact_email
from m02_runtime.contracts import ConfigInvalid, RuntimeOpenRequest
from m15_pipeline.api import run_command
from m15_pipeline.contracts import (
    BuildCommand,
    EventSink,
    OperatorPrompt,
    PackNotFoundError,
    PipelineCommand,
    PipelineEvent,
    PipelineResult,
    ResumeCommand,
    ReviewPlanView,
    ReviewReady,
)
from m16_cli.contracts import (
    MODULE_ID,
    CliTerminal,
    CliUsageError,
    ExitCode,
    HelpAction,
    InitAction,
    PipelineAction,
    SelfTestAction,
)
from m16_cli.handoff import TerminalOperatorPrompt
from m16_cli.init_prompt import collect_init_command
from m16_cli.parser import parse_cli_args
from m16_cli.renderer import format_event, render_result

type CommandRunner = Callable[
    [RuntimeContext, PipelineCommand, EventSink, OperatorPrompt], PipelineResult
]
type SelfTestRunner = Callable[[Path, Path | None, Path], ExitCode]


@dataclass(frozen=True)
class CliRuntimeOptions:
    terminal: CliTerminal
    repo_root: Path
    cache_root: Path | None = None
    context: RuntimeContext | None = None
    command_runner: CommandRunner | None = None
    selftest_runner: SelfTestRunner | None = None


class _ConsoleEventSink:
    def __init__(self, terminal: CliTerminal) -> None:
        self._terminal = terminal
        self.review_plan: ReviewPlanView | None = None

    def __call__(self, event: PipelineEvent) -> None:
        if isinstance(event, ReviewReady):
            self.review_plan = event.plan
        self._terminal.write_line(format_event(event))


def _redact_command_email(context: RuntimeContext, command: PipelineCommand) -> None:
    if isinstance(command, (BuildCommand, ResumeCommand)) and command.contact_email is not None:
        redact_contact_email(context.logger, command.contact_email.get_secret_value())


def _execute_in_context(
    context: RuntimeContext,
    action: InitAction | PipelineAction,
    options: CliRuntimeOptions,
) -> ExitCode:
    terminal = options.terminal
    runner = options.command_runner or run_command
    sink = _ConsoleEventSink(terminal)
    prompt = TerminalOperatorPrompt(terminal, context.clock, context.logger)
    try:
        command = (
            collect_init_command(terminal, context.logger)
            if isinstance(action, InitAction)
            else action.command
        )
        _redact_command_email(context, command)
        context.logger.event(MODULE_ID, "INFO", "cli_command_started", {"kind": command.kind})
        result = runner(context, command, sink, prompt)
    except CliUsageError as error:
        context.logger.event(MODULE_ID, "WARNING", "cli_usage_error", {"error": str(error)})
        terminal.write_line(str(error))
        terminal.write_line("status: failed")
        return 1
    except (PackNotFoundError, ConfigInvalid, OSError) as error:
        context.logger.event(MODULE_ID, "ERROR", "cli_command_failed", {"error": str(error)})
        terminal.write_line(str(error))
        terminal.write_line("status: failed")
        return 1
    except KeyboardInterrupt:
        context.cancel.cancel()
        context.logger.event(MODULE_ID, "WARNING", "cli_interrupted", {})
        terminal.write_line("status: cancelled")
        return 1
    lines, exit_code = render_result(result, sink.review_plan)
    for line in lines:
        terminal.write_line(line)
    context.logger.event(
        MODULE_ID, "INFO", "cli_command_finished", {"kind": command.kind, "exit_code": exit_code}
    )
    return exit_code


def _run_with_runtime(action: InitAction | PipelineAction, options: CliRuntimeOptions) -> ExitCode:
    if options.context is not None:
        return _execute_in_context(options.context, action, options)
    request = RuntimeOpenRequest(
        repo_root=options.repo_root,
        process_kind="cli",
        cache_root=options.cache_root,
    )
    try:
        with open_runtime(request) as context:
            return _execute_in_context(context, action, options)
    except (ConfigInvalid, OSError) as error:
        options.terminal.write_line(str(error))
        options.terminal.write_line("status: failed")
        return 1


def _run_selftest_action(action: SelfTestAction, options: CliRuntimeOptions) -> ExitCode:
    if options.selftest_runner is None:
        options.terminal.write_line("self-test runner is not configured")
        options.terminal.write_line("status: failed")
        return 1
    return options.selftest_runner(action.root, action.cache_root, action.report)


def execute_cli(argv: Sequence[str], options: CliRuntimeOptions) -> ExitCode:
    try:
        action = parse_cli_args(argv)
    except CliUsageError as error:
        options.terminal.write_line(str(error))
        options.terminal.write_line("status: failed")
        return 1
    if isinstance(action, HelpAction):
        options.terminal.write_line(action.text.rstrip("\n"))
        return 0
    if isinstance(action, SelfTestAction):
        return _run_selftest_action(action, options)
    return _run_with_runtime(action, options)
