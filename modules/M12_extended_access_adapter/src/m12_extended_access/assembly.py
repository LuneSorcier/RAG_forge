from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import ExecutionMode
from m12_extended_access.access import AccessSettings, ExtendedAccessAdapter, SourcePlan
from m12_extended_access.config_loading import (
    active_sources,
    endpoint_order,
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
DEFAULT_HANDOFF_SECONDS: int = 300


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
    if not active:
        return ()
    merged = load_selector_mapping(context)
    mirrors = load_mirror_urls(context, config)
    plans: list[SourcePlan] = []
    for name, entry in active.items():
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
        configured=bool(active_sources(config)),
    )
    context.logger.event(
        MODULE_ID,
        "INFO",
        "extended_access_built",
        {"sources": len(plans), "execution_mode": execution_mode},
    )
    return ExtendedAccessAdapter(context, plans, settings, handoff, launcher)
