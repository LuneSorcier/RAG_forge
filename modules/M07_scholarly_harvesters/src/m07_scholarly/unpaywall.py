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

UNPAYWALL_BASE_URL: str = "https://api.unpaywall.org/v2"
UNPAYWALL_NAME: str = "unpaywall"
HTTP_NOT_FOUND: int = 404


def _location_urls(
    payload: dict[str, JsonValue],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    best = mapping_value(payload.get("best_oa_location"))
    locations = [
        loc
        for entry in list_value(payload.get("oa_locations"))
        if (loc := mapping_value(entry)) is not None
    ]
    ordered = ([best] if best is not None else []) + locations
    pdf_urls = dedupe_http_urls([string_value(loc.get("url_for_pdf")) for loc in ordered])
    fallback_urls = dedupe_http_urls([string_value(loc.get("url")) for loc in ordered])
    return (pdf_urls, fallback_urls)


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
        pdf_urls, fallback_urls = _location_urls(payload)
        chosen = pdf_urls if pdf_urls else fallback_urls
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
