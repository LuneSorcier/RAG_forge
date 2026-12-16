from typing import override
from urllib.parse import quote

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import JsonValue, LanguageCode, SourceKind
from m06_harvest_core.api import user_agent
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
    ProviderHttpError,
    ProviderNotConfigured,
    ProviderResponseInvalid,
)
from m09_community_web.contracts import CommunityProviderSettings
from m09_community_web.parsing import (
    MODULE_ID,
    clean_plain_text,
    collect_round_robin,
    extract_year,
    mapping_value,
    require_json_list,
    require_json_object,
    string_value,
)
from m09_community_web.providers_stack_exchange import COMMUNITY_SETTINGS_SECTION

WIKIPEDIA_PROVIDER_NAME: str = "wikipedia"
WIKIPEDIA_PRIORITY_RANK: int = 12
WIKIPEDIA_LICENSE: str = "CC BY-SA 4.0"
WIKIPEDIA_FORBIDDEN_STATUS: int = 403
WIKIPEDIA_CONTACT_ERROR: str = "Wikipedia asks for a contact email: set harvest.contact_email"


def wikipedia_search_url(language: LanguageCode) -> str:
    return f"https://{language}.wikipedia.org/w/api.php"


def encode_wikipedia_title(title: str) -> str:
    return quote(title.replace(" ", "_"), safe="")


def _wikipedia_terms(group: LanguageQueries) -> tuple[str, ...]:
    academic = tuple(cleaned for term in group.academic_queries if (cleaned := term.strip()))
    if academic:
        return academic
    return tuple(cleaned for term in group.web_queries if (cleaned := term.strip()))


def parse_wikipedia_hit(raw_hit: JsonValue, language: LanguageCode) -> DiscoveredCandidate | None:
    hit = mapping_value(raw_hit)
    if hit is None:
        return None
    raw_title = string_value(hit.get("title"))
    if raw_title is None:
        return None
    title = clean_plain_text(raw_title)
    if not title:
        return None
    encoded = encode_wikipedia_title(raw_title)
    landing_url = f"https://{language}.wikipedia.org/wiki/{encoded}"
    rest_html_url = f"https://{language}.wikipedia.org/api/rest_v1/page/html/{encoded}"
    return DiscoveredCandidate(
        provider_name=WIKIPEDIA_PROVIDER_NAME,
        provider_priority_rank=WIKIPEDIA_PRIORITY_RANK,
        source_kind="web_page",
        title=title,
        authors=(),
        publication_year=extract_year(hit.get("timestamp")),
        doi=None,
        isbn=None,
        arxiv_id=None,
        landing_url=landing_url,
        open_download_urls=(rest_html_url,),
        abstract_or_snippet=clean_plain_text(string_value(hit.get("snippet"))),
        license_label=WIKIPEDIA_LICENSE,
        language=language,
        language_from_record=True,
    )


class WikipediaProvider(HarvestProvider):
    def __init__(self, context: RuntimeContext, *, contact_email: str | None = None) -> None:
        settings = context.section(COMMUNITY_SETTINGS_SECTION, CommunityProviderSettings)
        self._enabled = settings.wikipedia_enabled
        self._user_agent = user_agent(context, contact_email=contact_email)
        self._logger = context.logger

    @property
    @override
    def name(self) -> str:
        return WIKIPEDIA_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("web_page",)

    @property
    @override
    def priority_rank(self) -> int:
        return WIKIPEDIA_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        if not self._enabled:
            self._logger.event(
                MODULE_ID,
                "INFO",
                "provider_skipped_unconfigured",
                {"provider": WIKIPEDIA_PROVIDER_NAME, "reason": "disabled"},
            )
            message = "Wikipedia provider is disabled in settings"
            raise ProviderNotConfigured(message)
        limit = query.max_candidates_per_provider_language
        results: list[DiscoveredCandidate] = []
        for lang_group in query.language_queries:
            buckets = [
                self._search_term(term, lang_group.language, limit, http)
                for term in _wikipedia_terms(lang_group)
            ]
            results.extend(collect_round_robin(buckets, limit))
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            {"provider": WIKIPEDIA_PROVIDER_NAME, "candidate_count": len(results)},
        )
        return tuple(results)

    def _search_term(
        self,
        term: str,
        language: LanguageCode,
        limit: int,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        params = {
            "action": "query",
            "list": "search",
            "srsearch": term,
            "srlimit": str(limit),
            "format": "json",
            "utf8": "1",
        }
        headers = {"User-Agent": self._user_agent}
        try:
            raw_payload = http.get_json(wikipedia_search_url(language), params, headers=headers)
        except ProviderHttpError as error:
            if error.status_code == WIKIPEDIA_FORBIDDEN_STATUS:
                self._logger.event(
                    MODULE_ID,
                    "ERROR",
                    "wikipedia_contact_email_required",
                    {"language": language},
                )
                raise ProviderResponseInvalid(WIKIPEDIA_CONTACT_ERROR) from None
            raise
        payload = require_json_object(raw_payload, WIKIPEDIA_PROVIDER_NAME)
        query_block = mapping_value(payload.get("query"))
        if query_block is None:
            message = "wikipedia payload field 'query' is not an object"
            raise ProviderResponseInvalid(message)
        hits = require_json_list(query_block.get("search"), WIKIPEDIA_PROVIDER_NAME, "search")
        parsed = [parse_wikipedia_hit(entry, language) for entry in hits]
        return tuple(candidate for candidate in parsed if candidate is not None)
