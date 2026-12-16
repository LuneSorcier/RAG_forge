from typing import override
from urllib.parse import quote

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

OPENALEX_DOI_BASE_URL: str = "https://api.openalex.org/works/doi:"
OPENALEX_DOI_NAME: str = "openalex_doi"
HTTP_NOT_FOUND: int = 404


def _ordered_openalex_locations(payload: dict[str, JsonValue]) -> list[dict[str, JsonValue]]:
    best = mapping_value(payload.get("best_oa_location"))
    locations = [
        loc
        for entry in list_value(payload.get("locations"))
        if (loc := mapping_value(entry)) is not None
    ]
    return ([best] if best is not None else []) + locations


def _openalex_oa_urls(payload: dict[str, JsonValue]) -> tuple[str, ...]:
    ordered = _ordered_openalex_locations(payload)
    pdf_urls = [
        string_value(loc.get("pdf_url")) for loc in ordered if loc.get("is_oa") is not False
    ]
    oa_landing_urls = [
        string_value(loc.get("landing_page_url")) for loc in ordered if loc.get("is_oa") is True
    ]
    oa_block = mapping_value(payload.get("open_access"))
    fallback_oa = (
        [string_value(oa_block.get("oa_url"))]
        if oa_block is not None and oa_block.get("is_oa") is True
        else []
    )
    return dedupe_http_urls([*pdf_urls, *oa_landing_urls, *fallback_oa])


class OpenAlexDoiLocator(OpenAccessLocator):
    def __init__(self, contact_email: str, logger: RunLogger) -> None:
        self._contact_email = contact_email.strip()
        self._logger = logger

    @override
    def locate(self, doi: str, http: PoliteHttpClient) -> tuple[str, ...]:
        cleaned_doi = normalize_doi(doi)
        if cleaned_doi is None:
            return ()
        payload = self._fetch_payload(cleaned_doi, http)
        if payload is None:
            return ()
        chosen = _openalex_oa_urls(payload)
        self._logger.event(
            MODULE_ID,
            "INFO",
            "openalex_doi_lookup_completed",
            {"doi": cleaned_doi, "link_count": len(chosen)},
        )
        return chosen

    def _fetch_payload(
        self, cleaned_doi: str, http: PoliteHttpClient
    ) -> dict[str, JsonValue] | None:
        url = f"{OPENALEX_DOI_BASE_URL}{quote(cleaned_doi, safe='/')}"
        secret_params = {"mailto": self._contact_email} if self._contact_email else None
        try:
            raw_payload = http.get_json(url, {}, secret_params=secret_params)
        except ProviderHttpError as error:
            if error.status_code == HTTP_NOT_FOUND:
                self._logger.event(
                    MODULE_ID, "INFO", "openalex_doi_lookup_not_found", {"doi": cleaned_doi}
                )
                return None
            raise
        return require_json_object(raw_payload, OPENALEX_DOI_NAME)


class CompositeOpenAccessLocator(OpenAccessLocator):
    def __init__(self, locators: tuple[OpenAccessLocator, ...], logger: RunLogger) -> None:
        self._locators = locators
        self._logger = logger

    @override
    def locate(self, doi: str, http: PoliteHttpClient) -> tuple[str, ...]:
        for index, locator in enumerate(self._locators):
            links = locator.locate(doi, http)
            if links:
                if index > 0:
                    self._logger.event(
                        MODULE_ID,
                        "INFO",
                        "oa_locator_fallback_succeeded",
                        {
                            "doi": normalize_doi(doi) or "",
                            "locator_index": index,
                            "link_count": len(links),
                        },
                    )
                return links
        return ()
