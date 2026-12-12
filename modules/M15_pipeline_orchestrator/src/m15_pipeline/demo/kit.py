from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from m02_runtime.contracts import ExecutionMode
from m03_llm_gateway.api import FakeLlmGateway
from m04_embeddings.api import FakeEmbeddingEngine
from m04_embeddings.contracts import EmbeddingEngine
from m10_acquisition_planner.contracts import AcquisitionPlan, DownloadLink, PlannedSourceItem
from m11_staging_guard.contracts import DestinationPolicy
from m15_pipeline.demo.adapters import (
    SIGN_IN_PAGE_NAME,
    DemoExtendedAccess,
    DemoHarvestProvider,
    DemoHttpClient,
    DemoLocator,
    OperatorGate,
    demo_candidate,
)
from m15_pipeline.demo.answers import brief_draft_answer, score_batch_answers
from m15_pipeline.demo.content import (
    HTML_TYPE,
    PDF_TYPE,
    SIGN_IN_PAGE_HTML,
    DemoSource,
    all_sources,
    handoff_sources,
    standard_sources,
)
from m15_pipeline.demo.server import DEMO_PATH_PREFIX, LOOPBACK_HOST, DemoFile, serve_demo_files
from m15_pipeline.services import AcquisitionServices, PlanningServices

type DemoVariant = Literal["standard", "handoff"]

DEMO_SLUG_PREFIX: str = "demo-"
STANDARD_BUDGETS: tuple[int, int] = (5, 1)
HANDOFF_BUDGETS: tuple[int, int] = (2, 1)


def _sources_for(variant: DemoVariant) -> tuple[DemoSource, ...]:
    return standard_sources() if variant == "standard" else handoff_sources()


def _demo_files() -> dict[str, DemoFile]:
    files = {
        source.file_name: DemoFile(body=source.file_bytes(), content_type=PDF_TYPE)
        for source in all_sources()
    }
    files[SIGN_IN_PAGE_NAME] = DemoFile(SIGN_IN_PAGE_HTML.encode("utf-8"), HTML_TYPE)
    return files


def _rebound_url(url: str, port: int) -> str:
    parts = urlsplit(url)
    if parts.hostname != LOOPBACK_HOST or not parts.path.startswith(DEMO_PATH_PREFIX):
        return url
    return urlunsplit((parts.scheme, f"{LOOPBACK_HOST}:{port}", parts.path, "", ""))


def _rebound_item(item: PlannedSourceItem, port: int) -> PlannedSourceItem:
    links = tuple(
        DownloadLink(url=_rebound_url(link.url, port), channel=link.channel)
        for link in item.download_links
    )
    return item.model_copy(update={"download_links": links})


def is_demo_slug(topic_slug: str) -> bool:
    return topic_slug.startswith(DEMO_SLUG_PREFIX)


def demo_budgets(variant: DemoVariant) -> tuple[int, int]:
    return STANDARD_BUDGETS if variant == "standard" else HANDOFF_BUDGETS


@dataclass(frozen=True)
class DemoKit:
    port: int
    engine: EmbeddingEngine

    def planning(self, variant: DemoVariant, llm_batch_size: int) -> PlanningServices:
        sources = _sources_for(variant)
        answers = (brief_draft_answer(), *score_batch_answers(len(sources), llm_batch_size))
        candidates = tuple(demo_candidate(source, self.port) for source in sources)
        return PlanningServices(
            llm=FakeLlmGateway(answers),
            engine=self.engine,
            providers=(DemoHarvestProvider(candidates),),
            locator=DemoLocator(),
            http=DemoHttpClient(),
        )

    def acquisition(
        self, mode: ExecutionMode, operator: OperatorGate, user_agent: str
    ) -> AcquisitionServices:
        gated = next(source for source in handoff_sources() if not source.open_link)
        return AcquisitionServices(
            engine=self.engine,
            extended=DemoExtendedAccess(gated, self.port, mode, operator),
            policy=DestinationPolicy(user_agent=user_agent, allowed_loopback_ports=(self.port,)),
        )

    def rebind(self, plan: AcquisitionPlan) -> AcquisitionPlan:
        items = tuple(_rebound_item(item, self.port) for item in plan.items)
        return plan.model_copy(update={"items": items})


@contextmanager
def open_demo_kit() -> Iterator[DemoKit]:
    with serve_demo_files(_demo_files()) as port:
        yield DemoKit(port=port, engine=FakeEmbeddingEngine())
