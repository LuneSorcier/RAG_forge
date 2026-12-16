import re
from dataclasses import dataclass
from typing import override

from ddgs.exceptions import DDGSException, RatelimitException, TimeoutException

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
    ProviderHttpError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m09_community_web.contracts import (
    BackendQuotaExhausted,
    WebProviderSettings,
    WebResult,
    WebSearchBackend,
)
from m09_community_web.parsing import (
    MODULE_ID,
    build_web_download_urls,
    clean_plain_text,
    collect_round_robin,
    extract_arxiv_from_url,
    extract_doi_from_url,
    is_blocked_non_document_host,
)

WEB_SEARCH_PROVIDER_NAME: str = "web_search"
WEB_SEARCH_PRIORITY_RANK: int = 13
WEB_SETTINGS_SECTION: str = "providers.web"
KEY_REJECTED_STATUS_CODES: frozenset[int] = frozenset({401, 403})
DOCUMENT_OPERATOR_SUFFIX: str = "filetype:pdf"
QUOTED_PHRASE_PATTERN: re.Pattern[str] = re.compile(r'"[^"]+"')


@dataclass(frozen=True)
class _PlannedWebQuery:
    text: str
    requires_operators: bool


def _normalize_query(term: str) -> str:
    return " ".join(term.split())


def _apply_quoted_phrase(seed: str, web_queries: tuple[str, ...]) -> str:
    for web_term in web_queries:
        for match in QUOTED_PHRASE_PATTERN.finditer(web_term):
            phrase = match.group(0)[1:-1].strip()
            if not phrase:
                continue
            pattern = re.compile(rf"(?<!\w){re.escape(phrase)}(?!\w)", re.IGNORECASE)
            found = pattern.search(seed)
            if found is not None:
                return f'{seed[: found.start()]}"{found.group(0)}"{seed[found.end() :]}'
    return seed


def _select_document_seed(group: LanguageQueries) -> str:
    academic = [_normalize_query(term) for term in group.academic_queries if _normalize_query(term)]
    if not academic:
        return ""
    for term in academic:
        if QUOTED_PHRASE_PATTERN.search(term):
            return term
    return _apply_quoted_phrase(academic[0], group.web_queries)


def _plan_language_queries(
    group: LanguageQueries, *, document_variants: bool
) -> tuple[_PlannedWebQuery, ...]:
    planned: list[_PlannedWebQuery] = []
    seen: set[str] = set()
    if document_variants:
        seed = _select_document_seed(group)
        if seed:
            query_text = (
                seed
                if DOCUMENT_OPERATOR_SUFFIX in seed.lower()
                else f"{seed} {DOCUMENT_OPERATOR_SUFFIX}"
            )
            seen.add(query_text.casefold())
            planned.append(_PlannedWebQuery(text=query_text, requires_operators=True))
    for term in group.web_queries:
        cleaned = _normalize_query(term)
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            planned.append(_PlannedWebQuery(text=cleaned, requires_operators=False))
    return tuple(planned)


def _result_to_candidate(result: WebResult, language: LanguageCode) -> DiscoveredCandidate:
    title = clean_plain_text(result.title) or result.url
    arxiv_id = extract_arxiv_from_url(result.url)
    return DiscoveredCandidate(
        provider_name=WEB_SEARCH_PROVIDER_NAME,
        provider_priority_rank=WEB_SEARCH_PRIORITY_RANK,
        source_kind="web_page",
        title=title,
        authors=(),
        publication_year=None,
        doi=extract_doi_from_url(result.url),
        isbn=None,
        arxiv_id=arxiv_id,
        landing_url=result.url,
        open_download_urls=build_web_download_urls(result.url, arxiv_id),
        abstract_or_snippet=clean_plain_text(result.snippet),
        license_label=None,
        language=language,
        language_from_record=False,
    )


class WebSearchProvider(HarvestProvider):
    def __init__(
        self,
        context: RuntimeContext,
        backends: tuple[WebSearchBackend, ...],
        *,
        settings: WebProviderSettings | None = None,
    ) -> None:
        resolved = (
            settings
            if settings is not None
            else context.section(WEB_SETTINGS_SECTION, WebProviderSettings)
        )
        self._backends = backends
        self._max_results_per_query = resolved.max_results_per_query
        self._document_query_variants = resolved.document_query_variants
        self._logger = context.logger
        self._cancel = context.cancel
        self._exhausted_backends: set[str] = set()
        self._rejected_backends: set[str] = set()

    @property
    @override
    def name(self) -> str:
        return WEB_SEARCH_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("web_page",)

    @property
    @override
    def priority_rank(self) -> int:
        return WEB_SEARCH_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        if not self._backends:
            self._logger.event(
                MODULE_ID,
                "INFO",
                "provider_skipped_unconfigured",
                {"provider": WEB_SEARCH_PROVIDER_NAME, "reason": "no_configured_backends"},
            )
            message = "No web search backend is configured"
            raise ProviderNotConfigured(message)
        limit = query.max_candidates_per_provider_language
        results: list[DiscoveredCandidate] = []
        for lang_group in query.language_queries:
            if self._all_backends_unavailable():
                break
            results.extend(self._search_language(lang_group, limit, http))
        if self._all_backends_exhausted():
            message = "Every configured web search backend exhausted its free quota"
            raise ProviderRateLimited(message)
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            {"provider": WEB_SEARCH_PROVIDER_NAME, "candidate_count": len(results)},
        )
        return tuple(results)

    def _all_backends_exhausted(self) -> bool:
        return bool(self._backends) and all(
            backend.name in self._exhausted_backends for backend in self._backends
        )

    def _all_backends_unavailable(self) -> bool:
        unavailable = self._exhausted_backends | self._rejected_backends
        return bool(self._backends) and all(
            backend.name in unavailable for backend in self._backends
        )

    def _search_language(
        self, group: LanguageQueries, limit: int, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        planned = _plan_language_queries(group, document_variants=self._document_query_variants)
        buckets: list[tuple[DiscoveredCandidate, ...]] = []
        for item in planned:
            if self._all_backends_unavailable():
                break
            buckets.append(self._dispatch_query(item, group.language, http))
        return collect_round_robin(buckets, limit)

    def _dispatch_query(
        self,
        planned: _PlannedWebQuery,
        language: LanguageCode,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        unavailable = self._exhausted_backends | self._rejected_backends
        eligible = [
            backend
            for backend in self._backends
            if backend.name not in unavailable
            and (not planned.requires_operators or backend.supports_operators)
        ]
        if planned.requires_operators and not eligible:
            self._logger.event(
                MODULE_ID,
                "INFO",
                "document_query_skipped_no_operator_backend",
                {"language": language},
            )
            return ()
        for backend in eligible:
            self._cancel.raise_if_cancelled()
            outcome = self._try_backend(backend, planned.text, language, http)
            if outcome is not None:
                return tuple(
                    _result_to_candidate(entry, language)
                    for entry in outcome
                    if not is_blocked_non_document_host(entry.url)
                )
        return ()

    def _try_backend(
        self,
        backend: WebSearchBackend,
        query_text: str,
        language: LanguageCode,
        http: PoliteHttpClient,
    ) -> tuple[WebResult, ...] | None:
        try:
            return backend.search(query_text, language, self._max_results_per_query, http)
        except (BackendQuotaExhausted, RatelimitException):
            self._exhausted_backends.add(backend.name)
            self._logger.event(
                MODULE_ID,
                "WARNING",
                "backend_quota_exhausted",
                {"backend": backend.name},
            )
            return None
        except ProviderHttpError as error:
            self._handle_http_error(backend.name, error)
            return None
        except (ProviderTimeout, ProviderResponseInvalid, TimeoutException, DDGSException) as err:
            self._logger.event(
                MODULE_ID,
                "WARNING",
                "backend_query_failed",
                {"backend": backend.name, "error_type": type(err).__name__},
            )
            return None

    def _handle_http_error(self, backend_name: str, error: ProviderHttpError) -> None:
        if error.status_code in KEY_REJECTED_STATUS_CODES:
            self._rejected_backends.add(backend_name)
            self._logger.event(
                MODULE_ID,
                "WARNING",
                "backend_key_rejected",
                {"backend": backend_name, "status_code": error.status_code},
            )
            return
        self._logger.event(
            MODULE_ID,
            "WARNING",
            "backend_query_failed",
            {"backend": backend_name, "status_code": error.status_code},
        )
