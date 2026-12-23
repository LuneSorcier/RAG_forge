from collections.abc import Callable

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import ExecutionMode
from m11_staging_guard.contracts import ExtendedAccessPort
from m12_extended_access.assembly import assemble_port, close_port
from m12_extended_access.browser_install import install_with_logging
from m12_extended_access.cli import run_cli
from m12_extended_access.config_loading import (
    extended_access_configured,
    load_sources_config,
    only_non_browser_sources,
    requires_browser_sources,
)
from m12_extended_access.contracts import (
    EndpointHealthReport,
    InstallReport,
    OperatorHandoff,
    TelegramAuthClientFactory,
    TelegramSettingsManagerProtocol,
)
from m12_extended_access.health import check_source_endpoints
from m12_extended_access.playwright_driver import PlaywrightLauncher
from m12_extended_access.telegram.manager import create_telegram_manager

__all__ = (
    "build_extended_access",
    "check_endpoints",
    "close_extended_access",
    "create_telegram_settings_manager",
    "install_browser",
    "is_configured",
    "main",
    "only_non_browser_sources",
    "requires_browser",
)

DEFAULT_TIMEOUT_SECONDS: float = 10.0


def _launcher(context: RuntimeContext) -> PlaywrightLauncher:
    config = load_sources_config(context)
    timeout = float(config.health_check_timeout_seconds) if config else DEFAULT_TIMEOUT_SECONDS
    return PlaywrightLauncher(context.paths.browsers_dir, timeout, logger=context.logger)


def is_configured(context: RuntimeContext) -> bool:
    return extended_access_configured(context)


def requires_browser(context: RuntimeContext) -> bool:
    return requires_browser_sources(context)


def close_extended_access(port: ExtendedAccessPort) -> None:
    close_port(port)


def create_telegram_settings_manager(
    context: RuntimeContext,
    *,
    auth_client_factory: TelegramAuthClientFactory | None = None,
    monotonic: Callable[[], float] | None = None,
) -> TelegramSettingsManagerProtocol:
    return create_telegram_manager(
        context, auth_client_factory=auth_client_factory, monotonic=monotonic
    )


def build_extended_access(
    context: RuntimeContext,
    handoff: OperatorHandoff,
    execution_mode: ExecutionMode,
    health: tuple[EndpointHealthReport, ...],
) -> ExtendedAccessPort:
    return assemble_port(context, handoff, execution_mode, health, _launcher(context))


def check_endpoints(context: RuntimeContext) -> tuple[EndpointHealthReport, ...]:
    return check_source_endpoints(context, _launcher(context))


def install_browser(context: RuntimeContext) -> InstallReport:
    return install_with_logging(context)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
