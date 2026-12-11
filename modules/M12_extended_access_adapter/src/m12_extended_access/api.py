from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import ExecutionMode
from m11_staging_guard.contracts import ExtendedAccessPort
from m12_extended_access.assembly import assemble_adapter
from m12_extended_access.browser_install import install_chromium
from m12_extended_access.cli import run_cli
from m12_extended_access.config_loading import extended_access_configured, load_sources_config
from m12_extended_access.contracts import (
    MODULE_ID,
    EndpointHealthReport,
    InstallReport,
    OperatorHandoff,
)
from m12_extended_access.health import check_source_endpoints
from m12_extended_access.playwright_driver import PlaywrightLauncher

__all__ = (
    "build_extended_access",
    "check_endpoints",
    "install_browser",
    "is_configured",
    "main",
)

DEFAULT_TIMEOUT_SECONDS: float = 10.0


def _launcher(context: RuntimeContext) -> PlaywrightLauncher:
    config = load_sources_config(context)
    timeout = float(config.health_check_timeout_seconds) if config else DEFAULT_TIMEOUT_SECONDS
    return PlaywrightLauncher(context.paths.browsers_dir, timeout)


def is_configured(context: RuntimeContext) -> bool:
    return extended_access_configured(context)


def build_extended_access(
    context: RuntimeContext,
    handoff: OperatorHandoff,
    execution_mode: ExecutionMode,
    health: tuple[EndpointHealthReport, ...],
) -> ExtendedAccessPort:
    return assemble_adapter(context, handoff, execution_mode, health, _launcher(context))


def check_endpoints(context: RuntimeContext) -> tuple[EndpointHealthReport, ...]:
    return check_source_endpoints(context, _launcher(context))


def install_browser(context: RuntimeContext) -> InstallReport:
    context.logger.event(MODULE_ID, "INFO", "browser_install_started", {})
    report = install_chromium(context.paths.browsers_dir)
    context.logger.event(
        MODULE_ID, "INFO" if report.ok else "ERROR", "browser_install_finished", {"ok": report.ok}
    )
    return report


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
