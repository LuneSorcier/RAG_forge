from dataclasses import dataclass
from typing import override

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import JsonValue, LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
    ProviderRateLimited,
)
from m09_community_web.contracts import CommunityProviderSettings
from m09_community_web.parsing import (
    MODULE_ID,
    clean_plain_text,
    collect_round_robin,
    http_url_value,
    int_value,
    list_value,
    mapping_value,
    number_value,
    require_json_list,
    require_json_object,
    string_value,
    year_from_epoch,
)
from m09_community_web.regions import STACK_EXCHANGE_LANGUAGES, sites_for_language

STACK_EXCHANGE_PROVIDER_NAME: str = "stack_exchange"
STACK_EXCHANGE_PRIORITY_RANK: int = 10
STACK_EXCHANGE_SEARCH_URL: str = "https://api.stackexchange.com/2.3/search/advanced"
COMMUNITY_SETTINGS_SECTION: str = "providers.community"


@dataclass(frozen=True)
class _SiteSearchRequest:
    term: str
    site: str
    language: LanguageCode
    limit: int


def _author_tuple(item: dict[str, JsonValue]) -> tuple[str, ...]:
    owner = mapping_value(item.get("owner"))
    display = string_value(owner.get("display_name")) if owner is not None else None
    cleaned = clean_plain_text(display)
    return (cleaned,) if cleaned else ()


def _snippet_text(item: dict[str, JsonValue]) -> str:
    body = clean_plain_text(string_value(item.get("body")))
    if body:
        return body
    tags = [tag for entry in list_value(item.get("tags")) if (tag := string_value(entry))]
    return ", ".join(tags)


def parse_stack_exchange_item(
    raw_item: JsonValue, query_language: LanguageCode
) -> DiscoveredCandidate | None:
    item = mapping_value(raw_item)
    if item is None:
        return None
    title = clean_plain_text(string_value(item.get("title")))
    landing_url = http_url_value(item.get("link"))
    if not title or landing_url is None:
        return None
    return DiscoveredCandidate(
        provider_name=STACK_EXCHANGE_PROVIDER_NAME,
        provider_priority_rank=STACK_EXCHANGE_PRIORITY_RANK,
        source_kind="web_community",
        title=title,
        authors=_author_tuple(item),
        publication_year=year_from_epoch(item.get("creation_date")),
        doi=None,
        isbn=None,
        arxiv_id=None,
        landing_url=landing_url,
        open_download_urls=(landing_url,),
        abstract_or_snippet=_snippet_text(item),
        license_label=string_value(item.get("content_license")),
        language=query_language,
        language_from_record=False,
    )


class StackExchangeProvider(HarvestProvider):
    def __init__(self, context: RuntimeContext) -> None:
        settings = context.section(COMMUNITY_SETTINGS_SECTION, CommunityProviderSettings)
        secret = context.secret(settings.stack_exchange_key_secret)
        self._api_key: str | None = secret.get_secret_value().strip() if secret else None
        self._sites = settings.stack_exchange_sites
        self._logger = context.logger
        self._clock = context.clock
        self._cancel = context.cancel
        self._backoff_until: float = 0.0
        self._quota_exhausted: bool = False

    @property
    @override
    def name(self) -> str:
        return STACK_EXCHANGE_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("web_community",)

    @property
    @override
    def priority_rank(self) -> int:
        return STACK_EXCHANGE_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return STACK_EXCHANGE_LANGUAGES

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        if self._is_quota_exhausted():
            message = "Stack Exchange daily quota is exhausted for this run"
            raise ProviderRateLimited(message)
        results: list[DiscoveredCandidate] = []
        limit = query.max_candidates_per_provider_language
        for lang_group in query.language_queries:
            if self._is_quota_exhausted():
                break
            results.extend(
                self._search_language(lang_group.language, lang_group.web_queries, limit, http)
            )
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            {"provider": STACK_EXCHANGE_PROVIDER_NAME, "candidate_count": len(results)},
        )
        return tuple(results)

    def _is_quota_exhausted(self) -> bool:
        return self._quota_exhausted

    def _search_language(
        self,
        language: LanguageCode,
        terms: tuple[str, ...],
        limit: int,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        sites = sites_for_language(language, self._sites)
        if not sites:
            return ()
        buckets: list[tuple[DiscoveredCandidate, ...]] = []
        for term in terms:
            cleaned = term.strip()
            if not cleaned:
                continue
            for site in sites:
                if self._is_quota_exhausted():
                    break
                request = _SiteSearchRequest(
                    term=cleaned, site=site, language=language, limit=limit
                )
                buckets.append(self._search_site(request, http))
        return collect_round_robin(buckets, limit)

    def _search_site(
        self,
        request: _SiteSearchRequest,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        self._wait_for_backoff()
        params = {
            "q": request.term,
            "site": request.site,
            "order": "desc",
            "sort": "relevance",
            "pagesize": str(request.limit),
            "filter": "withbody",
        }
        secret_params = {"key": self._api_key} if self._api_key else None
        payload = require_json_object(
            http.get_json(STACK_EXCHANGE_SEARCH_URL, params, secret_params=secret_params),
            STACK_EXCHANGE_PROVIDER_NAME,
        )
        self._apply_limits(payload)
        items = require_json_list(payload.get("items"), STACK_EXCHANGE_PROVIDER_NAME, "items")
        parsed = [parse_stack_exchange_item(entry, request.language) for entry in items]
        return tuple(candidate for candidate in parsed if candidate is not None)

    def _wait_for_backoff(self) -> None:
        self._cancel.raise_if_cancelled()
        remaining = self._backoff_until - self._clock.monotonic()
        if remaining > 0:
            self._clock.sleep(remaining)
        self._cancel.raise_if_cancelled()

    def _apply_limits(self, payload: dict[str, JsonValue]) -> None:
        backoff = number_value(payload.get("backoff"))
        if backoff is not None and backoff > 0:
            self._backoff_until = max(self._backoff_until, self._clock.monotonic() + backoff)
            self._logger.event(
                MODULE_ID,
                "WARNING",
                "stack_exchange_backoff",
                {"backoff_seconds": backoff},
            )
        quota_remaining = int_value(payload.get("quota_remaining"))
        if quota_remaining is not None and quota_remaining <= 0:
            self._quota_exhausted = True
            self._logger.event(
                MODULE_ID,
                "WARNING",
                "stack_exchange_quota_exhausted",
                {"quota_remaining": quota_remaining},
            )
