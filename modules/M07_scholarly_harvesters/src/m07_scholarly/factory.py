from m02_runtime.api import RuntimeContext
from m06_harvest_core.contracts import HarvestProvider, HarvestSettings, OpenAccessLocator
from m07_scholarly.contracts import ScholarlyProviderSettings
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


def build_scholarly_providers(context: RuntimeContext) -> tuple[HarvestProvider, ...]:
    harvest_settings = context.section(HARVEST_SECTION, HarvestSettings)
    scholarly_settings = context.section(SCHOLARLY_SECTION, ScholarlyProviderSettings)
    contact_email = harvest_settings.contact_email.strip()
    core_secret = context.secret(scholarly_settings.core_api_key_secret)
    s2_secret = context.secret(scholarly_settings.semantic_scholar_api_key_secret)
    core_key = None if core_secret is None else core_secret.get_secret_value()
    s2_key = None if s2_secret is None else s2_secret.get_secret_value()
    providers: tuple[HarvestProvider, ...] = (
        OpenAlexProvider(contact_email, context.logger),
        CrossrefProvider(contact_email, context.logger),
        SemanticScholarProvider(s2_key, context.logger),
        PubMedProvider(contact_email, context.logger),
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
            "contact_email_configured": bool(contact_email),
            "core_configured": core_secret is not None,
            "semantic_scholar_key_configured": s2_secret is not None,
        },
    )
    return providers


def build_unpaywall_locator(context: RuntimeContext) -> OpenAccessLocator:
    harvest_settings = context.section(HARVEST_SECTION, HarvestSettings)
    contact_email = harvest_settings.contact_email.strip()
    context.logger.event(
        MODULE_ID,
        "INFO",
        "unpaywall_locator_built",
        {"configured": bool(contact_email)},
    )
    return UnpaywallLocator(contact_email, context.logger)
