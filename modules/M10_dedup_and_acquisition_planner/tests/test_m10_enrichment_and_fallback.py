from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import override

import pytest
from pydantic import ValidationError

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.api import FakeLlmGateway
from m04_embeddings.api import FakeEmbeddingEngine
from m04_embeddings.contracts import E5_DIMENSIONS, EmbeddingBatch, EmbeddingEngine, EmbeddingUsage
from m05_query_planner.contracts import PlanningMode, SemanticResearchBrief
from m06_harvest_core.contracts import DiscoveredCandidate, HarvestBatch
from m10_acquisition_planner.contracts import (
    AcquisitionPlanRequest,
    PlannerAdapters,
    RankingSettings,
)
from m10_acquisition_planner.planner import build_plan
from m10_acquisition_planner.selftest.builders import ListLocator, candidate
from m10_acquisition_planner.selftest.fakes import OfflineHttpClient


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


class SpyEmbeddingEngine(EmbeddingEngine):
    def __init__(self) -> None:
        self._delegate = FakeEmbeddingEngine()
        self.query_texts: list[str] = []

    @property
    @override
    def model_id(self) -> str:
        return self._delegate.model_id

    @property
    @override
    def dimensions(self) -> int:
        return self._delegate.dimensions

    @override
    def embed(self, texts: Sequence[str], usage: EmbeddingUsage) -> EmbeddingBatch:
        if usage == "query":
            self.query_texts.extend(texts)
        return self._delegate.embed(texts, usage)

    @override
    def count_tokens(self, text: str) -> int:
        return self._delegate.count_tokens(text)

    @override
    def relevance(self, cosine: float) -> float:
        return self._delegate.relevance(cosine)


class FixedScoreEmbeddingEngine(EmbeddingEngine):
    def __init__(self, scores_by_title: Mapping[str, float]) -> None:
        self._scores = dict(scores_by_title)

    @property
    @override
    def model_id(self) -> str:
        return "fixed-score-384"

    @property
    @override
    def dimensions(self) -> int:
        return E5_DIMENSIONS

    @override
    def embed(self, texts: Sequence[str], usage: EmbeddingUsage) -> EmbeddingBatch:
        if usage == "query":
            vec = (1.0, 0.0) + (0.0,) * (E5_DIMENSIONS - 2)
            return EmbeddingBatch(
                model_id=self.model_id, dimensions=E5_DIMENSIONS, vectors=(vec,) * len(texts)
            )
        vectors: list[tuple[float, ...]] = []
        for text in texts:
            title = text.split("\n", 1)[0]
            score = self._scores.get(title, 0.0)
            orthogonal = (max(0.0, 1.0 - score * score)) ** 0.5
            vectors.append((score, orthogonal) + (0.0,) * (E5_DIMENSIONS - 2))
        return EmbeddingBatch(
            model_id=self.model_id, dimensions=E5_DIMENSIONS, vectors=tuple(vectors)
        )

    @override
    def count_tokens(self, text: str) -> int:
        return len(text.split())

    @override
    def relevance(self, cosine: float) -> float:
        return max(0.0, min(1.0, cosine))


def _sea_pineapple_brief(planning_mode: PlanningMode) -> SemanticResearchBrief:
    return SemanticResearchBrief(
        topic_slug="sea-pineapple",
        canonical_title="Aquaculture and Farming of Sea Pineapple",
        subject_domain="marine biology",
        prompt_language="en",
        core_themes=("sea pineapple", "aquaculture", "farming"),
        sub_questions=(),
        query_sets=(),
        inclusion_criteria=(),
        exclusion_criteria=(),
        source_budget=10,
        reserve_budget=5,
        brief_hash="0" * 64,
        planning_mode=planning_mode,
    )


def _enrichment_test_candidates() -> tuple[DiscoveredCandidate, ...]:
    return (
        candidate(
            "Aquaculture and Farming of Sea Pineapple",
            "https://link.springer.com/article/10.1007/s1",
            doi="10.1007/s1",
            open_download_urls=(
                "https://link.springer.com/article/10.1007/s1",
                "https://doi.org/10.1007/s1",
            ),
        ),
        candidate(
            "Sea Pineapple Biology",
            "https://www.sciencedirect.com/science/article/pii/S1",
            doi="10.1016/s1",
            open_download_urls=("https://www.sciencedirect.com/science/article/pii/S1",),
        ),
        candidate(
            "Sea Pineapple Harvest",
            "https://onlinelibrary.wiley.com/doi/10.1111/w1",
            doi="10.1111/w1",
            open_download_urls=("https://onlinelibrary.wiley.com/doi/10.1111/w1",),
        ),
        candidate(
            "Sea Pineapple Notes",
            "https://www.researchgate.net/publication/1",
            doi="10.1000/rg1",
            open_download_urls=("https://www.researchgate.net/publication/1",),
        ),
        candidate(
            "Sea Pineapple Open PDF",
            "https://arxiv.org/abs/2401.00001",
            doi="10.48550/arXiv.2401.00001",
            open_download_urls=("https://arxiv.org/pdf/2401.00001.pdf",),
        ),
    )


def test_enrichment_queries_unpaywall_when_publisher_or_non_pdf_links_exist(
    context: RuntimeContext,
) -> None:
    responses: dict[str, tuple[str, ...]] = {
        "10.1007/s1": (
            "https://repo.edu/bitstreams/1/content",
            "https://repo.edu/handle/1",
            "https://doi.org/10.1007/s1",
        ),
        "10.1016/s1": ("https://pmc.edu/pdf/s1.pdf",),
        "10.1111/w1": ("https://repo.edu/download/w1",),
        "10.1000/rg1": ("https://repo.edu/rg1.pdf",),
    }
    locator = ListLocator(lambda doi: responses.get(doi, ()))
    items = _enrichment_test_candidates()
    adapters = PlannerAdapters(
        llm=FakeLlmGateway(reachable=False),
        engine=FakeEmbeddingEngine(),
        locator=locator,
        http=OfflineHttpClient(),
    )
    request = AcquisitionPlanRequest(
        brief=_sea_pineapple_brief("llm"),
        harvest_batch=HarvestBatch(
            topic_slug="sea-pineapple", candidates=items, provider_statuses=()
        ),
    )
    write_section(context, "ranking", RankingSettings(fallback_min_semantic_score=0.0))
    plan = build_plan(context, request, adapters)
    assert set(locator.calls) == {"10.1007/s1", "10.1016/s1", "10.1111/w1", "10.1000/rg1"}
    assert len(locator.calls) == 4
    springer = next(item for item in plan.items if item.doi == "10.1007/s1")
    assert [(link.url, link.channel) for link in springer.download_links] == [
        ("https://repo.edu/bitstreams/1/content", "open_access_locator"),
        ("https://link.springer.com/article/10.1007/s1", "open_link"),
        ("https://repo.edu/handle/1", "open_access_locator"),
        ("https://doi.org/10.1007/s1", "open_link"),
    ]


def test_deterministic_fallback_queries_canonical_title_only(context: RuntimeContext) -> None:
    spy = SpyEmbeddingEngine()
    items = (candidate("Aquaculture and Farming of Sea Pineapple", "https://a.org/1"),)
    adapters = PlannerAdapters(
        llm=FakeLlmGateway(reachable=False),
        engine=spy,
        locator=ListLocator(lambda _doi: ()),
        http=OfflineHttpClient(),
    )
    fallback_req = AcquisitionPlanRequest(
        brief=_sea_pineapple_brief("deterministic_fallback"),
        harvest_batch=HarvestBatch(
            topic_slug="sea-pineapple", candidates=items, provider_statuses=()
        ),
    )
    build_plan(context, fallback_req, adapters)
    assert spy.query_texts == ["Aquaculture and Farming of Sea Pineapple"]

    llm_req = AcquisitionPlanRequest(
        brief=_sea_pineapple_brief("llm"),
        harvest_batch=HarvestBatch(
            topic_slug="sea-pineapple", candidates=items, provider_statuses=()
        ),
    )
    build_plan(context, llm_req, adapters)
    assert "sea pineapple" in spy.query_texts[-1]
    assert "aquaculture" in spy.query_texts[-1]


def test_embedding_only_enforces_fallback_cutoff_and_lexical_anchor_penalty(
    context: RuntimeContext,
) -> None:
    scores = {
        "Aquaculture and Farming of Sea Pineapple": 0.65,
        "Sea Pineapple Cultivation Guide": 0.45,
        "Pineapple Juice Processing and Nutrition": 0.62,
        "Pineapple Farming in Costa Rica": 0.62,
        "Freshwater Tilapia Aquaculture": 0.60,
        "マボヤの養殖技術": 0.72,
    }
    items = tuple(
        candidate(
            title,
            f"https://example.org/{index}",
            language="ja" if title == "マボヤの養殖技術" else "en",
            abstract_or_snippet=title,
        )
        for index, title in enumerate(scores)
    )
    adapters = PlannerAdapters(
        llm=FakeLlmGateway(reachable=False),
        engine=FixedScoreEmbeddingEngine(scores),
        locator=ListLocator(lambda _doi: ()),
        http=OfflineHttpClient(),
    )
    request = AcquisitionPlanRequest(
        brief=_sea_pineapple_brief("deterministic_fallback"),
        harvest_batch=HarvestBatch(
            topic_slug="sea-pineapple", candidates=items, provider_statuses=()
        ),
    )
    plan = build_plan(context, request, adapters)
    assert plan.ranking_mode == "embedding_only"
    assert [item.title for item in plan.items] == [
        "マボヤの養殖技術",
        "Aquaculture and Farming of Sea Pineapple",
    ]


def test_ranking_settings_validates_fallback_min_semantic_score() -> None:
    assert RankingSettings().fallback_min_semantic_score == 0.50
    with pytest.raises(ValidationError):
        RankingSettings.model_validate({"fallback_min_semantic_score": True})
    with pytest.raises(ValidationError):
        RankingSettings.model_validate({"fallback_min_semantic_score": 1.5})
