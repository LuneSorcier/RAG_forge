from collections.abc import Sequence

from m02_runtime.api import RuntimeContext
from m06_harvest_core.contracts import (
    OpenAccessLocator,
    PoliteHttpClient,
    ProviderHttpError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m10_acquisition_planner.contracts import MODULE_ID, DownloadLink
from m10_acquisition_planner.identifiers import is_pdf_link
from m10_acquisition_planner.merging import MergedSource


def _locate_links(
    context: RuntimeContext,
    source: MergedSource,
    locator: OpenAccessLocator,
    http: PoliteHttpClient,
) -> tuple[DownloadLink, ...]:
    if source.doi is None:
        return ()
    try:
        urls = locator.locate(source.doi, http)
    except (
        ProviderHttpError,
        ProviderNotConfigured,
        ProviderRateLimited,
        ProviderResponseInvalid,
        ProviderTimeout,
    ) as error:
        context.logger.event(
            MODULE_ID,
            "WARNING",
            "open_access_lookup_failed",
            {"canonical_id": source.canonical_id, "error": type(error).__name__},
        )
        return ()
    ordered = sorted(dict.fromkeys(urls), key=lambda url: not is_pdf_link(url))
    return tuple(DownloadLink(url=url, channel="open_access_locator") for url in ordered)


def enrich_open_links(
    context: RuntimeContext,
    sources: Sequence[MergedSource],
    locator: OpenAccessLocator,
    http: PoliteHttpClient,
) -> tuple[MergedSource, ...]:
    enriched: list[MergedSource] = []
    for source in sources:
        if source.download_links or source.doi is None:
            enriched.append(source)
            continue
        found = _locate_links(context, source, locator, http)
        if found:
            context.logger.event(
                MODULE_ID,
                "INFO",
                "open_access_link_added",
                {"canonical_id": source.canonical_id, "link_count": len(found)},
            )
        enriched.append(source.model_copy(update={"download_links": found}))
    return tuple(enriched)
