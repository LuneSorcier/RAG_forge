from contextlib import ExitStack

from m02_runtime.api import RuntimeContext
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
    ENDPOINT_WARNING,
    MODULE_ID,
    EndpointHealthReport,
    EndpointStatus,
    ExtendedSourceEntry,
)
from m12_extended_access.driver import BrowserLauncher, BrowserPage, BrowserStepError
from m12_extended_access.engine import open_checked
from m12_extended_access.telegram.cache_lookup import settings_ready
from m12_extended_access.telegram.models import TelegramSourceError
from m12_extended_access.telegram.store import load_settings


class _LazyPage:
    def __init__(self, launcher: BrowserLauncher, stack: ExitStack) -> None:
        self._launcher = launcher
        self._stack = stack
        self._page: BrowserPage | None = None

    def get(self) -> BrowserPage:
        if self._page is None:
            self._page = self._stack.enter_context(self._launcher.launch(headless=True))
        return self._page


def _skipped(name: str) -> EndpointHealthReport:
    return EndpointHealthReport(source_name=name, status="skipped_unconfigured")


def _probe(
    context: RuntimeContext, page: _LazyPage, name: str, url: str
) -> tuple[bool, int | None]:
    context.cancel.raise_if_cancelled()
    try:
        status = open_checked(page.get(), url)
    except BrowserStepError as error:
        payload = {"source": name, "url": url, "reason": str(error), "warning": ENDPOINT_WARNING}
        context.logger.event(MODULE_ID, "WARNING", "endpoint_unhealthy", payload)
        return False, error.status_code
    context.logger.event(MODULE_ID, "INFO", "endpoint_healthy", {"source": name, "url": url})
    return True, status


def _probe_source(
    context: RuntimeContext,
    page: _LazyPage,
    name: str,
    urls: tuple[str, ...],
) -> EndpointHealthReport:
    warning: str | None = None
    last_status: int | None = None
    for url in urls:
        answered, status = _probe(context, page, name, url)
        last_status = status
        if answered:
            verdict: EndpointStatus = "healthy" if url == urls[0] else "rotated_healthy"
            return EndpointHealthReport(
                source_name=name,
                configured_url=urls[0],
                active_url=url,
                status=verdict,
                http_status=status,
                warning_message=warning,
            )
        warning = ENDPOINT_WARNING
    return EndpointHealthReport(
        source_name=name,
        configured_url=urls[0] if urls else None,
        status="degraded_unavailable",
        http_status=last_status,
        warning_message=ENDPOINT_WARNING,
    )


def _invalid(name: str, entry: ExtendedSourceEntry, warning: str) -> EndpointHealthReport:
    return EndpointHealthReport(
        source_name=name,
        configured_url=entry.base_url,
        status="invalid_selectors",
        warning_message=warning,
    )


def _probe_telegram_source(
    context: RuntimeContext,
    name: str,
    entry: ExtendedSourceEntry,
) -> EndpointHealthReport:
    try:
        settings = load_settings(context.paths.repo_root, context=context)
    except TelegramSourceError as error:
        warning = f"{ENDPOINT_WARNING}: {error}"
        context.logger.event(
            MODULE_ID, "WARNING", "endpoint_unhealthy", {"source": name, "reason": str(error)}
        )
        return EndpointHealthReport(
            source_name=name,
            configured_url=entry.base_url,
            status="degraded_unavailable",
            warning_message=warning,
        )
    if not settings_ready(settings):
        warning = "Telegram fallback is enabled in config but not signed in"
        context.logger.event(
            MODULE_ID, "WARNING", "telegram_unconfigured", {"source": name, "warning": warning}
        )
        return EndpointHealthReport(
            source_name=name,
            configured_url=entry.base_url,
            status="skipped_unconfigured",
            warning_message=warning,
        )
    context.logger.event(
        MODULE_ID, "INFO", "endpoint_healthy", {"source": name, "url": entry.base_url}
    )
    return EndpointHealthReport(
        source_name=name,
        configured_url=entry.base_url,
        active_url=entry.base_url,
        status="healthy",
    )


def check_source_endpoints(
    context: RuntimeContext, launcher: BrowserLauncher
) -> tuple[EndpointHealthReport, ...]:
    config = load_sources_config(context)
    active = active_sources(config)
    if config is None or not active:
        context.logger.event(MODULE_ID, "INFO", "extended_access_unconfigured", {})
        names = tuple(config.sources) if config is not None else ()
        return tuple(_skipped(name) for name in names)
    needs_browser = has_browser_sources(config)
    merged = load_selector_mapping(context) if needs_browser else {}
    mirrors = load_mirror_urls(context, config) if needs_browser else ()
    reports: list[EndpointHealthReport] = []
    with ExitStack() as stack:
        page = _LazyPage(launcher, stack)
        for name, entry in config.sources.items():
            context.cancel.raise_if_cancelled()
            if name not in active:
                reports.append(_skipped(name))
                continue
            if entry.adapter == TELEGRAM_ADAPTER_NAME:
                reports.append(_probe_telegram_source(context, name, entry))
                continue
            lookup = lookup_adapter(merged, entry.adapter)
            if lookup.warning_message is not None:
                payload = {"source": name, "warning": lookup.warning_message}
                context.logger.event(MODULE_ID, "WARNING", "invalid_selectors", payload)
                reports.append(_invalid(name, entry, lookup.warning_message))
                continue
            urls = endpoint_order(entry, mirrors)
            reports.append(_probe_source(context, page, name, urls))
    return tuple(reports)
