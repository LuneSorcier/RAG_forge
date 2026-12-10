from m02_runtime.api import RuntimeContext
from m06_harvest_core.contracts import HarvestProvider, HarvestSettings
from m08_books_archives.providers_internet_archive import InternetArchiveProvider
from m08_books_archives.providers_open_library import MODULE_ID, OpenLibraryProvider

HARVEST_SECTION: str = "harvest"


def build_book_archive_providers(context: RuntimeContext) -> tuple[HarvestProvider, ...]:
    harvest_settings = context.section(HARVEST_SECTION, HarvestSettings)
    providers: tuple[HarvestProvider, ...] = (
        OpenLibraryProvider(context.logger),
        InternetArchiveProvider(context.logger),
    )
    context.logger.event(
        MODULE_ID,
        "INFO",
        "book_archive_providers_built",
        {
            "provider_count": len(providers),
            "contact_email_configured": bool(harvest_settings.contact_email.strip()),
        },
    )
    return providers
