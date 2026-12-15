from collections.abc import Sequence

from m02_runtime.api import RuntimeContext, redact_contact_email
from m02_runtime.contracts import normalize_contact_email
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    FixtureMode,
    HarvestBatch,
    HarvestProvider,
    HarvestQuery,
    HarvestSettings,
    PoliteHttpClient,
    ProviderStatus,
)
from m06_harvest_core.isolation import run_provider_isolated
from m06_harvest_core.polite_client import MODULE_ID, ClientParts, PoliteClient, build_user_agent
from m06_harvest_core.wire import HttpxWire

HARVEST_SECTION: str = "harvest"


def resolve_contact_email(context: RuntimeContext, *, contact_email: str | None = None) -> str:
    override = normalize_contact_email(contact_email)
    if override:
        redact_contact_email(context.logger, override)
        return override
    configured = context.section(HARVEST_SECTION, HarvestSettings).contact_email.strip()
    if configured:
        redact_contact_email(context.logger, configured)
    return configured


def user_agent(context: RuntimeContext, *, contact_email: str | None = None) -> str:
    return build_user_agent(resolve_contact_email(context, contact_email=contact_email))


def build_http_client(
    context: RuntimeContext,
    mode: FixtureMode,
    *,
    contact_email: str | None = None,
) -> PoliteHttpClient:
    settings = context.section(HARVEST_SECTION, HarvestSettings)
    resolved_email = resolve_contact_email(context, contact_email=contact_email)
    wire = HttpxWire(settings.request_timeout_seconds, build_user_agent(resolved_email))
    parts = ClientParts(
        settings=settings,
        mode=mode,
        clock=context.clock,
        wire=wire,
        logger=context.logger,
        cancel=context.cancel,
    )
    context.logger.event(MODULE_ID, "INFO", "http_client_built", {"fixture_mode": mode.kind})
    return PoliteClient(parts)


def _query_for(provider: HarvestProvider, query: HarvestQuery) -> HarvestQuery:
    supported = provider.supported_languages
    if supported is None:
        return query
    kept = tuple(item for item in query.language_queries if item.language in supported)
    return query.model_copy(update={"language_queries": kept})


def _log_status(context: RuntimeContext, status: ProviderStatus) -> None:
    context.logger.event(
        MODULE_ID,
        "INFO" if status.status == "ok" else "WARNING",
        "provider_finished",
        {
            "provider": status.provider_name,
            "status": status.status,
            "candidate_count": status.candidate_count,
            "message": status.message,
        },
    )


def run_harvest(
    context: RuntimeContext,
    query: HarvestQuery,
    providers: Sequence[HarvestProvider],
    http: PoliteHttpClient,
) -> HarvestBatch:
    context.cancel.raise_if_cancelled()
    context.logger.event(
        MODULE_ID,
        "INFO",
        "harvest_started",
        {"topic_slug": query.topic_slug, "provider_count": len(providers)},
    )
    statuses: list[ProviderStatus] = []
    candidates: list[DiscoveredCandidate] = []
    for provider in providers:
        context.cancel.raise_if_cancelled()
        status, found = run_provider_isolated(provider, _query_for(provider, query), http)
        _log_status(context, status)
        statuses.append(status)
        candidates.extend(found)
    context.logger.event(
        MODULE_ID, "INFO", "harvest_finished", {"candidate_count": len(candidates)}
    )
    return HarvestBatch(
        topic_slug=query.topic_slug,
        candidates=tuple(candidates),
        provider_statuses=tuple(statuses),
    )
