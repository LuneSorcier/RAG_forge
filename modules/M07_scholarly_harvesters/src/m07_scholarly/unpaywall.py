from typing import override
from urllib.parse import quote, urlsplit

from m02_runtime.api import RunLogger
from m02_runtime.contracts import JsonValue
from m06_harvest_core.contracts import OpenAccessLocator, PoliteHttpClient, ProviderHttpError
from m07_scholarly.parsing import (
    dedupe_http_urls,
    list_value,
    mapping_value,
    normalize_doi,
    require_json_object,
    string_value,
)
from m07_scholarly.providers_openalex import MODULE_ID

UNPAYWALL_BASE_URL: str = "https://api.unpaywall.org/v2"
UNPAYWALL_NAME: str = "unpaywall"
HTTP_NOT_FOUND: int = 404
DOI_REDIRECT_HOSTS: frozenset[str] = frozenset({"doi.org", "dx.doi.org"})
REPOSITORY_HOST_TYPE: str = "repository"


def _is_doi_url(url: str) -> bool:
    return (urlsplit(url).hostname or "").lower() in DOI_REDIRECT_HOSTS


def _ordered_locations(payload: dict[str, JsonValue]) -> list[dict[str, JsonValue]]:
    best = mapping_value(payload.get("best_oa_location"))
    locations = [
        loc
        for entry in list_value(payload.get("oa_locations"))
        if (loc := mapping_value(entry)) is not None
    ]
    return ([best] if best is not None else []) + locations


def _repository_urls(locations: list[dict[str, JsonValue]]) -> list[str]:
    urls: list[str] = []
    for loc in locations:
        if (string_value(loc.get("host_type")) or "").lower() != REPOSITORY_HOST_TYPE:
            continue
        urls.extend(
            candidate
            for key in ("url_for_landing_page", "url")
            if (candidate := string_value(loc.get(key))) is not None
        )
    return urls


def _partition_doi_urls(urls: list[str]) -> tuple[list[str], list[str]]:
    non_doi: list[str] = []
    doi_links: list[str] = []
    for url in urls:
        if _is_doi_url(url):
            doi_links.append(url)
        else:
            non_doi.append(url)
    return (non_doi, doi_links)


def _location_urls(payload: dict[str, JsonValue]) -> tuple[str, ...]:
    ordered = _ordered_locations(payload)
    pdf_urls = [string_value(loc.get("url_for_pdf")) for loc in ordered]
    repo_non_doi, repo_doi = _partition_doi_urls(_repository_urls(ordered))
    remaining = [url for loc in ordered if (url := string_value(loc.get("url"))) is not None]
    other_non_doi, other_doi = _partition_doi_urls(remaining)
    return dedupe_http_urls([*pdf_urls, *repo_non_doi, *other_non_doi, *repo_doi, *other_doi])


class UnpaywallLocator(OpenAccessLocator):
    def __init__(self, contact_email: str, logger: RunLogger) -> None:
        self._contact_email = contact_email.strip()
        self._logger = logger

    @override
    def locate(self, doi: str, http: PoliteHttpClient) -> tuple[str, ...]:
        if not self._contact_email:
            self._logger.event(
                MODULE_ID,
                "INFO",
                "unpaywall_skipped_unconfigured",
                {"reason": "missing_contact_email"},
            )
            return ()
        cleaned_doi = normalize_doi(doi)
        if cleaned_doi is None:
            return ()
        payload = self._fetch_payload(cleaned_doi, http)
        if payload is None or payload.get("is_oa") is False:
            return ()
        chosen = _location_urls(payload)
        self._logger.event(
            MODULE_ID,
            "INFO",
            "unpaywall_lookup_completed",
            {"doi": cleaned_doi, "link_count": len(chosen)},
        )
        return chosen

    def _fetch_payload(
        self, cleaned_doi: str, http: PoliteHttpClient
    ) -> dict[str, JsonValue] | None:
        url = f"{UNPAYWALL_BASE_URL}/{quote(cleaned_doi, safe='/')}"
        try:
            raw_payload = http.get_json(url, {}, secret_params={"email": self._contact_email})
        except ProviderHttpError as error:
            if error.status_code == HTTP_NOT_FOUND:
                self._logger.event(
                    MODULE_ID, "INFO", "unpaywall_lookup_not_found", {"doi": cleaned_doi}
                )
                return None
            raise
        return require_json_object(raw_payload, UNPAYWALL_NAME)
