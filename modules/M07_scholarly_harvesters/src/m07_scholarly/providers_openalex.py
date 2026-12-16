from typing import override
from urllib.parse import urlsplit

from m02_runtime.api import RunLogger
from m02_runtime.contracts import JsonValue, LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
)
from m07_scholarly.languages import OPENALEX_LANGUAGE_CODES, resolve_language
from m07_scholarly.parsing import (
    clean_plain_text,
    collect_round_robin,
    dedupe_http_urls,
    extract_year,
    list_value,
    mapping_value,
    normalize_doi,
    require_json_list,
    require_json_object,
    search_log_payload,
    string_value,
)

MODULE_ID: str = "M07"
OPENALEX_WORKS_URL: str = "https://api.openalex.org/works"
OPENALEX_PROVIDER_NAME: str = "openalex"
OPENALEX_PRIORITY_RANK: int = 1
DOI_REDIRECTOR_HOSTS: frozenset[str] = frozenset({"doi.org", "dx.doi.org"})


def _reconstruct_abstract(inverted_index: JsonValue) -> str:
    mapping = mapping_value(inverted_index)
    if mapping is None:
        return ""
    positioned: list[tuple[int, str]] = []
    for word, slots in mapping.items():
        if not isinstance(slots, list):
            continue
        positioned.extend(
            (slot, word)
            for slot in slots
            if isinstance(slot, int) and not isinstance(slot, bool) and slot >= 0
        )
    positioned.sort(key=lambda pair: pair[0])
    return clean_plain_text(" ".join(word for _, word in positioned))


def _extract_authors(work: dict[str, JsonValue]) -> tuple[str, ...]:
    names: list[str] = []
    for entry in list_value(work.get("authorships")):
        authorship = mapping_value(entry)
        author = mapping_value(authorship.get("author")) if authorship is not None else None
        name = string_value(author.get("display_name")) if author is not None else None
        if name is not None:
            names.append(name)
    return tuple(names)


def _is_doi_redirector(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return host in DOI_REDIRECTOR_HOSTS


def _oa_landing_urls(
    work: dict[str, JsonValue],
    best: dict[str, JsonValue] | None,
) -> list[str | None]:
    landings: list[str | None] = [
        string_value(best.get("landing_page_url")) if best is not None else None,
    ]
    for location_raw in list_value(work.get("locations")):
        location = mapping_value(location_raw)
        if location is not None and location.get("is_oa") is True:
            landings.append(string_value(location.get("landing_page_url")))
    return landings


def _extract_pdf_urls(work: dict[str, JsonValue]) -> tuple[str, ...]:
    best = mapping_value(work.get("best_oa_location"))
    primary = mapping_value(work.get("primary_location"))
    open_access = mapping_value(work.get("open_access"))
    pdf_urls: list[str | None] = [
        string_value(best.get("pdf_url")) if best is not None else None,
        string_value(primary.get("pdf_url")) if primary is not None else None,
    ]
    for location_raw in list_value(work.get("locations")):
        location = mapping_value(location_raw)
        if location is not None:
            pdf_urls.append(string_value(location.get("pdf_url")))
    oa_url = (
        string_value(open_access.get("oa_url"))
        if open_access is not None and open_access.get("is_oa") is True
        else None
    )
    deduped = dedupe_http_urls([*pdf_urls, oa_url, *_oa_landing_urls(work, best)])
    direct = tuple(url for url in deduped if not _is_doi_redirector(url))
    return direct if direct else deduped


def _extract_landing_url(work: dict[str, JsonValue], doi: str | None) -> str | None:
    primary = mapping_value(work.get("primary_location"))
    best = mapping_value(work.get("best_oa_location"))
    candidates = (
        string_value(primary.get("landing_page_url")) if primary is not None else None,
        string_value(best.get("landing_page_url")) if best is not None else None,
        f"https://doi.org/{doi}" if doi is not None else None,
        string_value(work.get("id")),
    )
    urls = dedupe_http_urls(candidates)
    return urls[0] if urls else None


def _extract_license(work: dict[str, JsonValue]) -> str | None:
    best = mapping_value(work.get("best_oa_location"))
    primary = mapping_value(work.get("primary_location"))
    best_license = string_value(best.get("license")) if best is not None else None
    if best_license is not None:
        return best_license
    return string_value(primary.get("license")) if primary is not None else None


def _parse_work(raw_work: JsonValue, query_language: LanguageCode) -> DiscoveredCandidate | None:
    work = mapping_value(raw_work)
    if work is None:
        return None
    title = clean_plain_text(
        string_value(work.get("display_name")) or string_value(work.get("title"))
    )
    doi = normalize_doi(string_value(work.get("doi")))
    landing_url = _extract_landing_url(work, doi)
    if not title or landing_url is None:
        return None
    language, language_from_record = resolve_language(
        string_value(work.get("language")), query_language
    )
    return DiscoveredCandidate(
        provider_name=OPENALEX_PROVIDER_NAME,
        provider_priority_rank=OPENALEX_PRIORITY_RANK,
        source_kind="academic_paper",
        title=title,
        authors=_extract_authors(work),
        publication_year=extract_year(work.get("publication_year")),
        doi=doi,
        isbn=None,
        arxiv_id=None,
        landing_url=landing_url,
        open_download_urls=_extract_pdf_urls(work),
        abstract_or_snippet=_reconstruct_abstract(work.get("abstract_inverted_index")),
        license_label=_extract_license(work),
        language=language,
        language_from_record=language_from_record,
    )


class OpenAlexProvider(HarvestProvider):
    def __init__(self, contact_email: str, logger: RunLogger) -> None:
        self._contact_email = contact_email.strip()
        self._logger = logger

    @property
    @override
    def name(self) -> str:
        return OPENALEX_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper",)

    @property
    @override
    def priority_rank(self) -> int:
        return OPENALEX_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        if not self._contact_email:
            self._logger.event(
                MODULE_ID,
                "INFO",
                "openalex_polite_pool_skipped",
                {"reason": "missing_contact_email"},
            )
        results: list[DiscoveredCandidate] = []
        for lang_group in query.language_queries:
            buckets = [
                self._search_term(
                    term, lang_group.language, query.max_candidates_per_provider_language, http
                )
                for term in lang_group.academic_queries
                if term.strip()
            ]
            results.extend(collect_round_robin(buckets, query.max_candidates_per_provider_language))
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            search_log_payload(OPENALEX_PROVIDER_NAME, results),
        )
        return tuple(results)

    def _search_term(
        self,
        term: str,
        language: LanguageCode,
        limit: int,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        params: dict[str, str] = {"search": term.strip(), "per-page": str(limit)}
        if language in OPENALEX_LANGUAGE_CODES:
            params["filter"] = f"language:{language}"
        secret_params = {"mailto": self._contact_email} if self._contact_email else None
        payload = require_json_object(
            http.get_json(OPENALEX_WORKS_URL, params, secret_params=secret_params),
            OPENALEX_PROVIDER_NAME,
        )
        items = require_json_list(payload.get("results"), OPENALEX_PROVIDER_NAME, "results")
        parsed = [_parse_work(item, language) for item in items]
        return tuple(item for item in parsed if item is not None)
