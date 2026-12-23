from typing import Protocol, override, runtime_checkable

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import ExecutionMode
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    ExtendedAccessPort,
    ExtendedFetchResult,
    ExtendedFetchStatus,
)
from m12_extended_access.access import AccessSettings, ExtendedAccessAdapter, SourcePlan
from m12_extended_access.adapters.telegram_docs import TelegramDocsAdapter
from m12_extended_access.config_loading import (
    TELEGRAM_ADAPTER_NAME,
    active_sources,
    endpoint_order,
    has_browser_sources,
    load_mirror_urls,
    load_selector_mapping,
    load_sources_config,
    lookup_adapter,
)
from m12_extended_access.contracts import (
    MODULE_ID,
    EndpointHealthReport,
    ExtendedSourcesConfig,
    OperatorHandoff,
    RequestDelayRange,
)
from m12_extended_access.driver import BrowserLauncher

TRIED_STATUSES: frozenset[str] = frozenset({"healthy", "rotated_healthy"})
SUCCESS_STATUSES: frozenset[ExtendedFetchStatus] = frozenset({"resolved_url", "local_file"})
DEFAULT_HANDOFF_SECONDS: int = 300


@runtime_checkable
class _ClosablePort(Protocol):
    def close(self) -> None: ...


def close_port(port: ExtendedAccessPort) -> None:
    if isinstance(port, _ClosablePort):
        port.close()


def _status_rank(status: ExtendedFetchStatus) -> int:
    if status == "handoff_deferred":
        return 3
    if status in {"unavailable", "error"}:
        return 2
    return 1


class CompositeExtendedAccessAdapter(ExtendedAccessPort):
    def __init__(self, ports: tuple[ExtendedAccessPort, ...]) -> None:
        self._ports = ports

    @override
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        best: ExtendedFetchResult | None = None
        for port in self._ports:
            result = port.find(target)
            if result.status in SUCCESS_STATUSES:
                return result
            if best is None or _status_rank(result.status) > _status_rank(best.status):
                best = result
        if best is not None:
            return best
        return ExtendedFetchResult(
            status="skipped_unconfigured",
            detail="No extended access sources are configured",
        )

    def close(self) -> None:
        for port in self._ports:
            close_port(port)


def _starting_at(urls: tuple[str, ...], active_url: str | None) -> tuple[str, ...]:
    if active_url is None or active_url not in urls:
        return urls
    return urls[urls.index(active_url) :]


def build_plans(
    context: RuntimeContext,
    config: ExtendedSourcesConfig,
    health: tuple[EndpointHealthReport, ...],
) -> tuple[SourcePlan, ...]:
    reports = {report.source_name: report for report in health}
    active = active_sources(config)
    if not active or not has_browser_sources(config):
        return ()
    merged = load_selector_mapping(context)
    mirrors = load_mirror_urls(context, config)
    plans: list[SourcePlan] = []
    for name, entry in active.items():
        if entry.adapter == TELEGRAM_ADAPTER_NAME:
            continue
        report = reports.get(name)
        if report is None or report.status not in TRIED_STATUSES:
            continue
        lookup = lookup_adapter(merged, entry.adapter)
        if lookup.selectors is None:
            continue
        urls = _starting_at(endpoint_order(entry, mirrors), report.active_url)
        plans.append(SourcePlan(name, entry, lookup.selectors, urls))
    return tuple(plans)


def assemble_adapter(
    context: RuntimeContext,
    handoff: OperatorHandoff,
    execution_mode: ExecutionMode,
    health: tuple[EndpointHealthReport, ...],
    launcher: BrowserLauncher,
) -> ExtendedAccessAdapter:
    config = load_sources_config(context)
    plans = build_plans(context, config, health) if config is not None else ()
    settings = AccessSettings(
        execution_mode=execution_mode,
        delay=config.request_delay_seconds if config else RequestDelayRange(min=0.0, max=0.0),
        handoff_timeout_seconds=(
            config.human_handoff_timeout_seconds if config else DEFAULT_HANDOFF_SECONDS
        ),
        configured=has_browser_sources(config),
    )
    context.logger.event(
        MODULE_ID,
        "INFO",
        "extended_access_built",
        {"sources": len(plans), "execution_mode": execution_mode},
    )
    return ExtendedAccessAdapter(context, plans, settings, handoff, launcher)


def assemble_port(
    context: RuntimeContext,
    handoff: OperatorHandoff,
    execution_mode: ExecutionMode,
    health: tuple[EndpointHealthReport, ...],
    launcher: BrowserLauncher,
) -> ExtendedAccessPort:
    config = load_sources_config(context)
    active = active_sources(config)
    if config is None or not active:
        return assemble_adapter(context, handoff, execution_mode, health, launcher)
    has_telegram = any(entry.adapter == TELEGRAM_ADAPTER_NAME for entry in active.values())
    has_browser = has_browser_sources(config)
    if has_telegram and not has_browser:
        context.logger.event(
            MODULE_ID,
            "INFO",
            "extended_access_built",
            {"sources": 1, "adapter": TELEGRAM_ADAPTER_NAME, "execution_mode": execution_mode},
        )
        return TelegramDocsAdapter(context)
    browser_adapter = assemble_adapter(context, handoff, execution_mode, health, launcher)
    if not has_telegram:
        return browser_adapter
    ports: list[ExtendedAccessPort] = []
    telegram_added = False
    browser_added = False
    for entry in active.values():
        if entry.adapter == TELEGRAM_ADAPTER_NAME and not telegram_added:
            ports.append(TelegramDocsAdapter(context))
            telegram_added = True
        elif entry.adapter != TELEGRAM_ADAPTER_NAME and not browser_added:
            ports.append(browser_adapter)
            browser_added = True
    return CompositeExtendedAccessAdapter(tuple(ports))
