from m02_runtime.api import RuntimeContext
from m06_harvest_core.api import resolve_contact_email
from m06_harvest_core.contracts import HarvestProvider
from m08_books_archives.providers_doab_oapen import DoabOapenProvider
from m08_books_archives.providers_google_books import GoogleBooksProvider
from m08_books_archives.providers_internet_archive import InternetArchiveProvider
from m08_books_archives.providers_open_library import MODULE_ID, OpenLibraryProvider

HARVEST_SECTION: str = "harvest"


def build_book_archive_providers(
    context: RuntimeContext, *, contact_email: str | None = None
) -> tuple[HarvestProvider, ...]:
    resolved_email = resolve_contact_email(context, contact_email=contact_email)
    providers: tuple[HarvestProvider, ...] = (
        OpenLibraryProvider(context.logger),
        InternetArchiveProvider(context.logger),
        GoogleBooksProvider(context.logger),
        DoabOapenProvider(context.logger),
    )
    context.logger.event(
        MODULE_ID,
        "INFO",
        "book_archive_providers_built",
        {
            "provider_count": len(providers),
            "contact_email_configured": bool(resolved_email),
        },
    )
    return providers
