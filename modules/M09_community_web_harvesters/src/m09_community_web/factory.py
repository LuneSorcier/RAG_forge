from m02_runtime.api import RuntimeContext
from m06_harvest_core.contracts import HarvestProvider, HarvestSettings
from m09_community_web.backends_ddgs import DdgsBackend, DdgsClient, LiveDdgsClient
from m09_community_web.backends_http import ExaBackend, SearxngBackend, TavilyBackend
from m09_community_web.contracts import WebBackendName, WebProviderSettings, WebSearchBackend
from m09_community_web.providers_reddit import RedditProvider
from m09_community_web.providers_stack_exchange import StackExchangeProvider
from m09_community_web.providers_web_search import WEB_SETTINGS_SECTION, WebSearchProvider
from m09_community_web.providers_wikipedia import WikipediaProvider

HARVEST_SETTINGS_SECTION: str = "harvest"


def _build_single_backend(
    context: RuntimeContext,
    backend_name: WebBackendName,
    settings: WebProviderSettings,
    ddgs_client: DdgsClient | None,
) -> WebSearchBackend | None:
    if backend_name == "tavily":
        secret = context.secret(settings.tavily_api_key_secret)
        return TavilyBackend(secret.get_secret_value()) if secret else None
    if backend_name == "exa":
        secret = context.secret(settings.exa_api_key_secret)
        return ExaBackend(secret.get_secret_value()) if secret else None
    if backend_name == "searxng":
        url = settings.searxng_url.strip()
        return SearxngBackend(url) if url else None
    harvest = context.section(HARVEST_SETTINGS_SECTION, HarvestSettings)
    resolved_client = (
        ddgs_client
        if ddgs_client is not None
        else LiveDdgsClient(timeout_seconds=harvest.request_timeout_seconds)
    )
    return DdgsBackend(
        clock=context.clock,
        min_interval_seconds=harvest.per_host_min_interval_seconds,
        cancel=context.cancel,
        client=resolved_client,
    )


def build_configured_web_backends(
    context: RuntimeContext,
    *,
    ddgs_client: DdgsClient | None = None,
) -> tuple[WebSearchBackend, ...]:
    settings = context.section(WEB_SETTINGS_SECTION, WebProviderSettings)
    seen: set[str] = set()
    configured: list[WebSearchBackend] = []
    for backend_name in settings.backends:
        if backend_name in seen:
            continue
        seen.add(backend_name)
        adapter = _build_single_backend(context, backend_name, settings, ddgs_client)
        if adapter is not None:
            configured.append(adapter)
    return tuple(configured)


def build_community_web_providers(
    context: RuntimeContext,
    *,
    ddgs_client: DdgsClient | None = None,
    contact_email: str | None = None,
) -> tuple[HarvestProvider, ...]:
    web_backends = build_configured_web_backends(context, ddgs_client=ddgs_client)
    return (
        StackExchangeProvider(context),
        RedditProvider(context),
        WikipediaProvider(context, contact_email=contact_email),
        WebSearchProvider(context, web_backends),
    )
