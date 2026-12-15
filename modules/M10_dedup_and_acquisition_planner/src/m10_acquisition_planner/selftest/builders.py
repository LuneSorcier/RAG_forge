import json
from collections.abc import Callable
from typing import override

from m02_runtime.api import RuntimeContext, write_section
from m02_runtime.contracts import CanonicalSourceId, LanguageCode
from m03_llm_gateway.api import FakeLlmGateway
from m03_llm_gateway.contracts import LlmGateway
from m04_embeddings.api import FakeEmbeddingEngine
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestBatch,
    OpenAccessLocator,
    PoliteHttpClient,
)
from m10_acquisition_planner.contracts import (
    AcquisitionPlan,
    AcquisitionPlanRequest,
    PlannerAdapters,
    RankingSettings,
)
from m10_acquisition_planner.planner import build_plan
from m10_acquisition_planner.selftest.dataset import research_brief
from m10_acquisition_planner.selftest.fakes import OfflineHttpClient

LOW_PRIORITY: tuple[str, int] = ("web_search", 13)
HIGH_PRIORITY: tuple[str, int] = ("openalex", 1)


def candidate(
    title: str,
    url: str,
    provider: tuple[str, int] = HIGH_PRIORITY,
    language: LanguageCode | None = "en",
    **extra: object,
) -> DiscoveredCandidate:
    fields: dict[str, object] = {
        "provider_name": provider[0],
        "provider_priority_rank": provider[1],
        "source_kind": "academic_paper",
        "title": title,
        "authors": ("A. Researcher",),
        "publication_year": 2023,
        "doi": None,
        "isbn": None,
        "arxiv_id": None,
        "landing_url": url,
        "open_download_urls": (),
        "abstract_or_snippet": f"{title}. Hybrid retrieval, dense retrieval, reranking.",
        "license_label": None,
        "language": language,
        "language_from_record": True,
    }
    return DiscoveredCandidate.model_validate(fields | extra)


class ListLocator(OpenAccessLocator):
    def __init__(self, action: Callable[[str], tuple[str, ...]]) -> None:
        self._action = action
        self.calls: list[str] = []

    @override
    def locate(self, doi: str, http: PoliteHttpClient) -> tuple[str, ...]:
        _ = http
        self.calls.append(doi)
        return self._action(doi)


def no_links(doi: str) -> tuple[str, ...]:
    _ = doi
    return ()


def scores_json(*entries: tuple[int, float]) -> str:
    return json.dumps(
        {"scores": [{"number": n, "score": s, "rationale": "ok"} for n, s in entries]}
    )


def plan_for(
    context: RuntimeContext,
    candidates: tuple[DiscoveredCandidate, ...],
    llm: LlmGateway | None = None,
    locator: OpenAccessLocator | None = None,
    excluded: tuple[CanonicalSourceId, ...] = (),
) -> AcquisitionPlan:
    adapters = PlannerAdapters(
        llm=llm or FakeLlmGateway(reachable=False),
        engine=FakeEmbeddingEngine(),
        locator=locator or ListLocator(no_links),
        http=OfflineHttpClient(),
    )
    request = AcquisitionPlanRequest(
        brief=research_brief(),
        harvest_batch=HarvestBatch(
            topic_slug="hybrid-retrieval-rag", candidates=candidates, provider_statuses=()
        ),
        excluded_canonical_ids=excluded,
    )
    return build_plan(context, request, adapters)


def lenient(context: RuntimeContext) -> None:
    write_section(
        context,
        "ranking",
        RankingSettings(min_semantic_score=0.0, fallback_min_semantic_score=0.0),
    )
