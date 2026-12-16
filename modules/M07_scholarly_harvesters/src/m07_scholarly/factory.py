from m02_runtime.api import RuntimeContext
from m06_harvest_core.api import resolve_contact_email
from m06_harvest_core.contracts import HarvestProvider, OpenAccessLocator
from m07_scholarly.contracts import ScholarlyProviderSettings
from m07_scholarly.oa_chain import CompositeOpenAccessLocator, OpenAlexDoiLocator
from m07_scholarly.providers_arxiv import ArxivProvider
from m07_scholarly.providers_core import CoreProvider
from m07_scholarly.providers_crossref import CrossrefProvider
from m07_scholarly.providers_doaj import DoajProvider
from m07_scholarly.providers_openalex import MODULE_ID, OpenAlexProvider
from m07_scholarly.providers_pubmed import PubMedProvider
from m07_scholarly.providers_semantic_scholar import SemanticScholarProvider
from m07_scholarly.unpaywall import UnpaywallLocator

HARVEST_SECTION: str = "harvest"
SCHOLARLY_SECTION: str = "providers.scholarly"


def build_scholarly_providers(
    context: RuntimeContext, *, contact_email: str | None = None
) -> tuple[HarvestProvider, ...]:
    scholarly_settings = context.section(SCHOLARLY_SECTION, ScholarlyProviderSettings)
    resolved_email = resolve_contact_email(context, contact_email=contact_email)
    core_secret = context.secret(scholarly_settings.core_api_key_secret)
    s2_secret = context.secret(scholarly_settings.semantic_scholar_api_key_secret)
    core_key = None if core_secret is None else core_secret.get_secret_value()
    s2_key = None if s2_secret is None else s2_secret.get_secret_value()
    providers: tuple[HarvestProvider, ...] = (
        OpenAlexProvider(resolved_email, context.logger),
        CrossrefProvider(resolved_email, context.logger),
        SemanticScholarProvider(s2_key, context.logger),
        PubMedProvider(resolved_email, context.logger),
        ArxivProvider(context.logger),
        CoreProvider(core_key, context.logger),
        DoajProvider(context.logger),
    )
    context.logger.event(
        MODULE_ID,
        "INFO",
        "scholarly_providers_built",
        {
            "provider_count": len(providers),
            "contact_email_configured": bool(resolved_email),
            "core_configured": core_secret is not None,
            "semantic_scholar_key_configured": s2_secret is not None,
        },
    )
    return providers


def build_unpaywall_locator(
    context: RuntimeContext, *, contact_email: str | None = None
) -> OpenAccessLocator:
    resolved_email = resolve_contact_email(context, contact_email=contact_email)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "unpaywall_locator_built",
        {"configured": bool(resolved_email)},
    )
    unpaywall = UnpaywallLocator(resolved_email, context.logger)
    if not resolved_email:
        return unpaywall
    openalex = OpenAlexDoiLocator(resolved_email, context.logger)
    return CompositeOpenAccessLocator((unpaywall, openalex), context.logger)


def build_open_access_locator(
    context: RuntimeContext, *, contact_email: str | None = None
) -> OpenAccessLocator:
    resolved_email = resolve_contact_email(context, contact_email=contact_email)
    unpaywall = UnpaywallLocator(resolved_email, context.logger)
    openalex = OpenAlexDoiLocator(resolved_email, context.logger)
    return CompositeOpenAccessLocator((unpaywall, openalex), context.logger)
