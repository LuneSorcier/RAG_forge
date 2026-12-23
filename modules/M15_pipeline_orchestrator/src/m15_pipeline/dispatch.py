from m02_runtime.api import RuntimeContext
from m15_pipeline.build_flow import run_build
from m15_pipeline.contracts import (
    MODULE_ID,
    BuildCommand,
    BuildDefaultsCommand,
    ConfigureLlmCommand,
    ConfirmPlanCommand,
    DoctorCommand,
    EventSink,
    GetReadingListCommand,
    ImportLocalSourceCommand,
    InspectCommand,
    ListPacksCommand,
    OperatorPrompt,
    PipelineCommand,
    PipelineResult,
    QueryCommand,
    ResumeCommand,
)
from m15_pipeline.doctor import run_doctor
from m15_pipeline.events import EventEmitter
from m15_pipeline.import_flow import run_import
from m15_pipeline.llm_setup import configure_llm
from m15_pipeline.queries import (
    run_build_defaults,
    run_inspect,
    run_list_packs,
    run_query,
    run_reading_list,
)
from m15_pipeline.resume_flow import run_confirm, run_resume

type InfoCommand = (
    QueryCommand
    | InspectCommand
    | ListPacksCommand
    | GetReadingListCommand
    | DoctorCommand
    | BuildDefaultsCommand
    | ConfigureLlmCommand
)


def _run_info_command(context: RuntimeContext, command: InfoCommand) -> PipelineResult:
    result: PipelineResult
    match command:
        case QueryCommand():
            result = run_query(context, command)
        case InspectCommand():
            result = run_inspect(context, command)
        case ListPacksCommand():
            result = run_list_packs(context)
        case GetReadingListCommand():
            result = run_reading_list(context, command)
        case DoctorCommand():
            result = run_doctor(context, command)
        case BuildDefaultsCommand():
            result = run_build_defaults(context)
        case ConfigureLlmCommand():
            result = configure_llm(context, command)
    return result


def dispatch_command(
    context: RuntimeContext, command: PipelineCommand, sink: EventSink, prompt: OperatorPrompt
) -> PipelineResult:
    context.logger.event(MODULE_ID, "INFO", "command_started", {"kind": command.kind})
    emitter = EventEmitter(context, sink)
    result: PipelineResult
    match command:
        case BuildCommand():
            result = run_build(context, command, emitter, prompt)
        case ResumeCommand():
            result = run_resume(context, command, emitter, prompt)
        case ConfirmPlanCommand():
            result = run_confirm(context, command, emitter, prompt)
        case ImportLocalSourceCommand():
            result = run_import(context, command, emitter)
        case _:
            result = _run_info_command(context, command)
    context.logger.event(MODULE_ID, "INFO", "command_finished", {"kind": command.kind})
    return result
