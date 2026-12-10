import base64
from typing import override

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import JsonValue, LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
    ProviderNotConfigured,
    ProviderResponseInvalid,
)
from m09_community_web.contracts import CommunityProviderSettings
from m09_community_web.parsing import (
    MODULE_ID,
    clean_plain_text,
    collect_round_robin,
    http_url_value,
    mapping_value,
    require_json_list,
    require_json_object,
    string_value,
    year_from_epoch,
)
from m09_community_web.providers_stack_exchange import COMMUNITY_SETTINGS_SECTION

REDDIT_PROVIDER_NAME: str = "reddit"
REDDIT_PRIORITY_RANK: int = 11
REDDIT_OAUTH_URL: str = "https://www.reddit.com/api/v1/access_token"
REDDIT_SEARCH_URL: str = "https://oauth.reddit.com/search"
REDDIT_WEB_BASE: str = "https://www.reddit.com"
DELETED_AUTHORS: frozenset[str] = frozenset({"[deleted]", "[removed]"})


def _reddit_landing(post: dict[str, JsonValue]) -> str | None:
    permalink = string_value(post.get("permalink"))
    if permalink is not None and permalink.startswith("/"):
        return f"{REDDIT_WEB_BASE}{permalink}"
    return http_url_value(post.get("url"))


def _reddit_author(post: dict[str, JsonValue]) -> tuple[str, ...]:
    author = clean_plain_text(string_value(post.get("author")))
    if not author or author.lower() in DELETED_AUTHORS:
        return ()
    return (author,)


def _reddit_snippet(post: dict[str, JsonValue]) -> str:
    body = clean_plain_text(string_value(post.get("selftext")))
    if body:
        return body
    return clean_plain_text(string_value(post.get("subreddit_name_prefixed")))


def parse_reddit_child(
    raw_child: JsonValue, query_language: LanguageCode
) -> DiscoveredCandidate | None:
    child = mapping_value(raw_child)
    post = mapping_value(child.get("data")) if child is not None else None
    if post is None:
        return None
    title = clean_plain_text(string_value(post.get("title")))
    landing_url = _reddit_landing(post)
    if not title or landing_url is None:
        return None
    return DiscoveredCandidate(
        provider_name=REDDIT_PROVIDER_NAME,
        provider_priority_rank=REDDIT_PRIORITY_RANK,
        source_kind="web_community",
        title=title,
        authors=_reddit_author(post),
        publication_year=year_from_epoch(post.get("created_utc")),
        doi=None,
        isbn=None,
        arxiv_id=None,
        landing_url=landing_url,
        open_download_urls=(landing_url,),
        abstract_or_snippet=_reddit_snippet(post),
        license_label=None,
        language=query_language,
        language_from_record=False,
    )


class RedditProvider(HarvestProvider):
    def __init__(self, context: RuntimeContext) -> None:
        settings = context.section(COMMUNITY_SETTINGS_SECTION, CommunityProviderSettings)
        client_id = context.secret(settings.reddit_client_id_secret)
        client_secret = context.secret(settings.reddit_client_secret_secret)
        self._client_id: str | None = client_id.get_secret_value().strip() if client_id else None
        self._client_secret: str | None = (
            client_secret.get_secret_value().strip() if client_secret else None
        )
        self._logger = context.logger
        self._bearer_token: str | None = None

    @property
    @override
    def name(self) -> str:
        return REDDIT_PROVIDER_NAME

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("web_community",)

    @property
    @override
    def priority_rank(self) -> int:
        return REDDIT_PRIORITY_RANK

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        if not self._client_id or not self._client_secret:
            self._logger.event(
                MODULE_ID,
                "INFO",
                "provider_skipped_unconfigured",
                {"provider": REDDIT_PROVIDER_NAME, "reason": "missing_credentials"},
            )
            message = "Reddit client credentials are not configured"
            raise ProviderNotConfigured(message)
        if not any(term.strip() for group in query.language_queries for term in group.web_queries):
            return ()
        self._ensure_token(http)
        limit = query.max_candidates_per_provider_language
        results: list[DiscoveredCandidate] = []
        for lang_group in query.language_queries:
            buckets = [
                self._search_term(term.strip(), lang_group.language, limit, http)
                for term in lang_group.web_queries
                if term.strip()
            ]
            results.extend(collect_round_robin(buckets, limit))
        self._logger.event(
            MODULE_ID,
            "INFO",
            "provider_search_completed",
            {"provider": REDDIT_PROVIDER_NAME, "candidate_count": len(results)},
        )
        return tuple(results)

    def _ensure_token(self, http: PoliteHttpClient) -> str:
        if self._bearer_token is not None:
            return self._bearer_token
        raw_pair = f"{self._client_id}:{self._client_secret}".encode()
        encoded = base64.b64encode(raw_pair).decode("ascii")
        self._logger.redact_value(encoded)
        payload = require_json_object(
            http.post_form(
                REDDIT_OAUTH_URL,
                {"grant_type": "client_credentials"},
                headers={"Authorization": f"Basic {encoded}"},
            ),
            REDDIT_PROVIDER_NAME,
        )
        token = string_value(payload.get("access_token"))
        if token is None:
            message = "Reddit OAuth2 response did not contain a valid access_token"
            raise ProviderResponseInvalid(message)
        self._logger.redact_value(token)
        self._bearer_token = token
        return token

    def _search_term(
        self,
        term: str,
        language: LanguageCode,
        limit: int,
        http: PoliteHttpClient,
    ) -> tuple[DiscoveredCandidate, ...]:
        token = self._ensure_token(http)
        params = {
            "q": term,
            "limit": str(limit),
            "sort": "relevance",
            "type": "link",
            "raw_json": "1",
        }
        headers = {"Authorization": f"Bearer {token}"}
        payload = require_json_object(
            http.get_json(REDDIT_SEARCH_URL, params, headers=headers),
            REDDIT_PROVIDER_NAME,
        )
        listing = mapping_value(payload.get("data"))
        if listing is None:
            message = "reddit payload field 'data' is not an object"
            raise ProviderResponseInvalid(message)
        children = require_json_list(listing.get("children"), REDDIT_PROVIDER_NAME, "children")
        parsed = [parse_reddit_child(entry, language) for entry in children]
        return tuple(candidate for candidate in parsed if candidate is not None)
