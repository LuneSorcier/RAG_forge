from collections.abc import Callable

from m02_runtime.api import RuntimeContext
from m12_extended_access.api import (
    create_telegram_settings_manager as _create_m12_telegram_manager,
)
from m12_extended_access.contracts import (
    TelegramApiError,
    TelegramAuthClientFactory,
    TelegramAuthClientProtocol,
    TelegramProbeOutcome,
    TelegramSettingsManagerProtocol,
    TelegramSourceError,
    TelegramStateSnapshot,
    TelegramTargetView,
    TelegramTestResult,
)
from m15_pipeline.cli import run_cli
from m15_pipeline.contracts import EventSink, OperatorPrompt, PipelineCommand, PipelineResult
from m15_pipeline.dispatch import dispatch_command

__all__ = (
    "TelegramApiError",
    "TelegramAuthClientFactory",
    "TelegramAuthClientProtocol",
    "TelegramProbeOutcome",
    "TelegramSettingsManagerProtocol",
    "TelegramSourceError",
    "TelegramStateSnapshot",
    "TelegramTargetView",
    "TelegramTestResult",
    "create_telegram_settings_manager",
    "main",
    "run_command",
)


def create_telegram_settings_manager(
    context: RuntimeContext,
    *,
    auth_client_factory: TelegramAuthClientFactory | None = None,
    monotonic: Callable[[], float] | None = None,
) -> TelegramSettingsManagerProtocol:
    return _create_m12_telegram_manager(
        context, auth_client_factory=auth_client_factory, monotonic=monotonic
    )


def run_command(
    context: RuntimeContext, command: PipelineCommand, sink: EventSink, prompt: OperatorPrompt
) -> PipelineResult:
    return dispatch_command(context, command, sink, prompt)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
