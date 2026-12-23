import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import override

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import JsonValue, LanguageCode
from m03_llm_gateway.api import build_gateway
from m03_llm_gateway.contracts import LlmGateway
from m04_embeddings.api import build_engine
from m04_embeddings.contracts import EmbeddingEngine
from m05_query_planner.contracts import InterlanguageResolver
from m06_harvest_core.api import build_http_client, user_agent
from m06_harvest_core.contracts import (
    FixtureMode,
    HarvestProvider,
    OpenAccessLocator,
    PoliteHttpClient,
    ProviderHttpError,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m07_scholarly.api import scholarly_providers, unpaywall_locator
from m08_books_archives.api import book_archive_providers
from m09_community_web.api import community_web_providers
from m11_staging_guard.contracts import DestinationPolicy, ExtendedAccessPort
from m15_pipeline.contracts import MODULE_ID

MAX_LOOKUP_SITES: int = 2
TITLE_QUALIFIER: re.Pattern[str] = re.compile(r"\s*[(\uff08][^()\uff08\uff09]*[)\uff09]\s*$")


def _json_object(value: JsonValue) -> dict[str, JsonValue]:
    return value if isinstance(value, dict) else {}


def _json_items(value: JsonValue) -> list[dict[str, JsonValue]]:
    return [_json_object(item) for item in value] if isinstance(value, list) else []


def _page_titles(site: LanguageCode, answer: JsonValue) -> dict[str, str]:
    pages = _json_items(_json_object(_json_object(answer).get("query")).get("pages"))
    page = pages[0] if pages else {}
    is_disambiguation = "disambiguation" in _json_object(page.get("pageprops"))
    if page.get("missing") is True or is_disambiguation:
        return {}
    named: list[tuple[JsonValue, JsonValue]] = [(site, page.get("title"))]
    named += [(item.get("lang"), item.get("title")) for item in _json_items(page.get("langlinks"))]
    return {
        language: TITLE_QUALIFIER.sub("", title)
        for language, title in named
        if isinstance(language, str) and isinstance(title, str)
    }


class WikimediaLabelResolver(InterlanguageResolver):
    def __init__(self, context: RuntimeContext, http: PoliteHttpClient) -> None:
        self._context = context
        self._http = http

    def _titles_on(self, site: LanguageCode, concept: str) -> dict[str, str]:
        params = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "redirects": "1",
            "prop": "langlinks|pageprops",
            "ppprop": "disambiguation",
            "lllimit": "max",
            "titles": concept.replace("|", " "),
        }
        return _page_titles(
            site, self._http.get_json(f"https://{site}.wikipedia.org/w/api.php", params)
        )

    @override
    def resolve_labels(
        self, concept: str, languages: tuple[LanguageCode, ...]
    ) -> Mapping[LanguageCode, str]:
        try:
            for site in languages[:MAX_LOOKUP_SITES]:
                titles = self._titles_on(site, concept)
                if titles:
                    return {code: titles[code] for code in languages if code in titles}
        except (
            ProviderHttpError,
            ProviderRateLimited,
            ProviderResponseInvalid,
            ProviderTimeout,
        ) as error:
            self._context.logger.event(
                MODULE_ID,
                "WARNING",
                "interlanguage_lookup_failed",
                {"concept": concept, "error": type(error).__name__},
            )
        return {}


@dataclass(frozen=True)
class PlanningServices:
    llm: LlmGateway
    engine: EmbeddingEngine
    providers: tuple[HarvestProvider, ...]
    locator: OpenAccessLocator
    http: PoliteHttpClient
    interlanguage_resolver: InterlanguageResolver | None = None


@dataclass(frozen=True)
class AcquisitionServices:
    engine: EmbeddingEngine
    extended: ExtendedAccessPort
    policy: DestinationPolicy


def production_planning(
    context: RuntimeContext,
    engine: EmbeddingEngine,
    *,
    contact_email: str | None = None,
) -> PlanningServices:
    providers = (
        *scholarly_providers(context, contact_email=contact_email),
        *book_archive_providers(context, contact_email=contact_email),
        *community_web_providers(context, contact_email=contact_email),
    )
    http = build_http_client(context, FixtureMode(kind="live"), contact_email=contact_email)
    return PlanningServices(
        llm=build_gateway(context),
        engine=engine,
        providers=providers,
        locator=unpaywall_locator(context, contact_email=contact_email),
        http=http,
        interlanguage_resolver=WikimediaLabelResolver(context, http),
    )


def production_engine(context: RuntimeContext, model_id: str | None = None) -> EmbeddingEngine:
    return build_engine(context, model_id)


def production_acquisition(
    context: RuntimeContext,
    engine: EmbeddingEngine,
    extended: ExtendedAccessPort,
    *,
    contact_email: str | None = None,
) -> AcquisitionServices:
    return AcquisitionServices(
        engine=engine,
        extended=extended,
        policy=DestinationPolicy(user_agent=user_agent(context, contact_email=contact_email)),
    )
