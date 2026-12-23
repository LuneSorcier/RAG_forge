from typing import override

from m02_runtime.api import RunLogger
from m02_runtime.contracts import LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
)
from m07_scholarly.languages import OPENALEX_LANGUAGE_CODES
from m07_scholarly.openalex_parsing import (
    OPENALEX_PRIORITY_RANK,
    OPENALEX_PROVIDER_NAME,
    parse_openalex_work,
)
from m07_scholarly.parsing import (
    require_json_list,
    require_json_object,
    search_log_payload,
)
from m07_scholarly.term_isolation import (
    SearchGroup,
    SingleTermSearch,
    TermIsolation,
    academic_language_terms,
)

MODULE_ID: str = "M07"
OPENALEX_WORKS_URL: str = "https://api.openalex.org/works"
OPENALEX_BOOK_FILTER: str = "type:book|monograph"
OPENALEX_CITATION_SORT: str = "cited_by_count:desc"
OPENALEX_BOOK_GROUP_LABEL: str = "books"


def _book_pass_terms(query: HarvestQuery) -> tuple[str, ...]:
    seen: set[str] = set()
    terms: list[str] = []
    for raw in (*query.mandatory_anchors, *query.canonical_work_queries):
        cleaned = " ".join(raw.split())
        if not cleaned:
            continue
        folded = cleaned.casefold()
        if folded not in seen:
            seen.add(folded)
            terms.append(cleaned)
    return tuple(terms)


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
        return ("academic_paper", "book")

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
        limit = query.max_candidates_per_provider_language
        groups = self._search_groups(query, limit, http)
        results = TermIsolation(MODULE_ID, OPENALEX_PROVIDER_NAME, self._logger).harvest_groups(
            groups, limit
        )
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            search_log_payload(OPENALEX_PROVIDER_NAME, results),
        )
        return results

    def _academic_searcher(
        self, language: LanguageCode, limit: int, http: PoliteHttpClient
    ) -> SingleTermSearch:
        def invoke(term: str) -> tuple[DiscoveredCandidate, ...]:
            return self._search_term(term, language, limit, http)

        return invoke

    def _book_searcher(self, limit: int, http: PoliteHttpClient) -> SingleTermSearch:
        def invoke(term: str) -> tuple[DiscoveredCandidate, ...]:
            return self._search_books(term, limit, http)

        return invoke

    def _search_groups(
        self, query: HarvestQuery, limit: int, http: PoliteHttpClient
    ) -> tuple[SearchGroup, ...]:
        groups = [
            SearchGroup(
                label=language,
                terms=terms,
                search=self._academic_searcher(language, limit, http),
            )
            for language, terms in academic_language_terms(query)
        ]
        book_terms = _book_pass_terms(query)
        if book_terms:
            groups.append(
                SearchGroup(
                    label=OPENALEX_BOOK_GROUP_LABEL,
                    terms=book_terms,
                    search=self._book_searcher(limit, http),
                )
            )
        return tuple(groups)

    def _fetch_works(
        self,
        params: dict[str, str],
        fallback_language: LanguageCode | None,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        secret_params = {"mailto": self._contact_email} if self._contact_email else None
        payload = require_json_object(
            http.get_json(OPENALEX_WORKS_URL, params, secret_params=secret_params),
            OPENALEX_PROVIDER_NAME,
        )
        items = require_json_list(payload.get("results"), OPENALEX_PROVIDER_NAME, "results")
        parsed = [parse_openalex_work(item, fallback_language) for item in items]
        return tuple(item for item in parsed if item is not None)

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
        return self._fetch_works(params, language, http)

    def _search_books(
        self,
        term: str,
        limit: int,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        params: dict[str, str] = {
            "search": term.strip(),
            "filter": OPENALEX_BOOK_FILTER,
            "sort": OPENALEX_CITATION_SORT,
            "per-page": str(limit),
        }
        return self._fetch_works(params, None, http)
