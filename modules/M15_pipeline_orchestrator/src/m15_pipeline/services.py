from dataclasses import dataclass

from m02_runtime.api import RuntimeContext
from m03_llm_gateway.api import build_gateway
from m03_llm_gateway.contracts import LlmGateway
from m04_embeddings.api import build_engine
from m04_embeddings.contracts import EmbeddingEngine
from m06_harvest_core.api import build_http_client, user_agent
from m06_harvest_core.contracts import (
    FixtureMode,
    HarvestProvider,
    OpenAccessLocator,
    PoliteHttpClient,
)
from m07_scholarly.api import scholarly_providers, unpaywall_locator
from m08_books_archives.api import book_archive_providers
from m09_community_web.api import community_web_providers
from m11_staging_guard.api import NoExtendedAccess
from m11_staging_guard.contracts import DestinationPolicy, ExtendedAccessPort


@dataclass(frozen=True)
class PlanningServices:
    llm: LlmGateway
    engine: EmbeddingEngine
    providers: tuple[HarvestProvider, ...]
    locator: OpenAccessLocator
    http: PoliteHttpClient


@dataclass(frozen=True)
class AcquisitionServices:
    engine: EmbeddingEngine
    extended: ExtendedAccessPort
    policy: DestinationPolicy


def production_planning(context: RuntimeContext, engine: EmbeddingEngine) -> PlanningServices:
    providers = (
        *scholarly_providers(context),
        *book_archive_providers(context),
        *community_web_providers(context),
    )
    return PlanningServices(
        llm=build_gateway(context),
        engine=engine,
        providers=providers,
        locator=unpaywall_locator(context),
        http=build_http_client(context, FixtureMode(kind="live")),
    )


def production_engine(context: RuntimeContext, model_id: str | None = None) -> EmbeddingEngine:
    return build_engine(context, model_id)


def production_acquisition(context: RuntimeContext, engine: EmbeddingEngine) -> AcquisitionServices:
    return AcquisitionServices(
        engine=engine,
        extended=NoExtendedAccess(),
        policy=DestinationPolicy(user_agent=user_agent(context)),
    )
