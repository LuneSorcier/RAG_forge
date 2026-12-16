from collections.abc import Sequence
from urllib.parse import urlsplit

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
from m10_acquisition_planner.contracts import MODULE_ID, DownloadChannel, DownloadLink
from m10_acquisition_planner.identifiers import (
    is_pdf_link,
    is_redirector_link,
    normalize_doi,
    ordered_links,
)
from m10_acquisition_planner.merging import MergedSource

PAYWALL_OR_BLOCKED_HOSTS: frozenset[str] = frozenset(
    {
        "link.springer.com",
        "sciencedirect.com",
        "onlinelibrary.wiley.com",
        "researchgate.net",
        "doi.org",
        "dx.doi.org",
        "linkinghub.elsevier.com",
    }
)
LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
MIN_PRINTABLE_ASCII: int = 32


def _is_loopback_host(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return host in LOOPBACK_HOSTS


def _has_doi_resolver_link(links: tuple[DownloadLink, ...], doi: str) -> bool:
    doi_url = f"https://doi.org/{doi}"
    return any(
        link.url.strip().lower() == doi_url
        or (is_redirector_link(link.url) and normalize_doi(link.url) == doi)
        for link in links
    )


def _with_doi_fallback(
    doi: str | None,
    links: tuple[DownloadLink, ...],
) -> tuple[DownloadLink, ...]:
    normalized = normalize_doi(doi)
    if normalized is None or any(
        ch.isspace() or ord(ch) < MIN_PRINTABLE_ASCII for ch in normalized
    ):
        return links
    has_public_link = any(not _is_loopback_host(link.url) for link in links)
    if not has_public_link or _has_doi_resolver_link(links, normalized):
        return links
    fallback = DownloadLink(url=f"https://doi.org/{normalized}", channel="open_access_locator")
    return _merge_download_links(links, (fallback,))


def _is_paywall_or_blocked_host(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return any(
        host == blocked or host.endswith(f".{blocked}") for blocked in PAYWALL_OR_BLOCKED_HOSTS
    )


def _needs_enrichment(source: MergedSource) -> bool:
    if source.doi is None:
        return False
    has_open_pdf = any(
        is_pdf_link(link.url) and not _is_paywall_or_blocked_host(link.url)
        for link in source.download_links
    )
    has_blocked_host = any(_is_paywall_or_blocked_host(link.url) for link in source.download_links)
    return (not has_open_pdf) or has_blocked_host


def _merge_download_links(
    existing: tuple[DownloadLink, ...], added: tuple[DownloadLink, ...]
) -> tuple[DownloadLink, ...]:
    channel_by_url: dict[str, DownloadChannel] = {}
    for link in (*existing, *added):
        cleaned = link.url.strip()
        if cleaned and cleaned not in channel_by_url:
            channel_by_url[cleaned] = link.channel
    return tuple(
        DownloadLink(url=url, channel=channel_by_url[url]) for url in ordered_links(channel_by_url)
    )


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
    return tuple(
        DownloadLink(url=url, channel="open_access_locator") for url in ordered_links(urls)
    )


def enrich_open_links(
    context: RuntimeContext,
    sources: Sequence[MergedSource],
    locator: OpenAccessLocator,
    http: PoliteHttpClient,
) -> tuple[MergedSource, ...]:
    enriched: list[MergedSource] = []
    for source in sources:
        context.cancel.raise_if_cancelled()
        found = _locate_links(context, source, locator, http) if _needs_enrichment(source) else ()
        existing_urls = {link.url.strip() for link in source.download_links if link.url.strip()}
        merged = _with_doi_fallback(source.doi, _merge_download_links(source.download_links, found))
        added_count = sum(1 for link in merged if link.url not in existing_urls)
        if added_count > 0:
            context.logger.event(
                MODULE_ID,
                "INFO",
                "open_access_link_added",
                {"canonical_id": source.canonical_id, "link_count": added_count},
            )
        enriched.append(
            source.model_copy(update={"download_links": merged})
            if merged != source.download_links
            else source
        )
    return tuple(enriched)
