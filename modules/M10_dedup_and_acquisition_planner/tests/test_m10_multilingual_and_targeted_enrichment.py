from collections.abc import Sequence
from pathlib import Path
from typing import override

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.api import FakeLlmGateway
from m04_embeddings.api import FakeEmbeddingEngine
from m04_embeddings.contracts import EmbeddingBatch, EmbeddingEngine, EmbeddingUsage
from m05_query_planner.contracts import LocalizedQuerySet, SemanticResearchBrief
from m06_harvest_core.contracts import DiscoveredCandidate, HarvestBatch
from m10_acquisition_planner.contracts import (
    AcquisitionPlanRequest,
    PlannerAdapters,
    RankingSettings,
)
from m10_acquisition_planner.merging import deduplicate
from m10_acquisition_planner.planner import build_plan
from m10_acquisition_planner.scoring import shortlist_by_cosine
from m10_acquisition_planner.selftest.builders import ListLocator, candidate
from m10_acquisition_planner.selftest.fakes import OfflineHttpClient


class SpyFakeEmbeddingEngine(EmbeddingEngine):
    def __init__(self) -> None:
        self._delegate = FakeEmbeddingEngine()
        self.query_batches: list[tuple[str, ...]] = []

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
            self.query_batches.append(tuple(texts))
        return self._delegate.embed(texts, usage)

    @override
    def count_tokens(self, text: str) -> int:
        return self._delegate.count_tokens(text)

    @override
    def relevance(self, cosine: float) -> float:
        return self._delegate.relevance(cosine)


def _multilingual_brief(source_budget: int) -> SemanticResearchBrief:
    return SemanticResearchBrief(
        topic_slug="sea-pineapple",
        canonical_title="Sea pineapple aquaculture",
        subject_domain="marine biology",
        prompt_language="en",
        core_themes=("Halocynthia roretzi", "sea pineapple"),
        sub_questions=(),
        query_sets=(
            LocalizedQuerySet(
                language="en",
                academic_queries=("Sea pineapple aquaculture",),
                book_queries=("Sea pineapple handbook",),
                web_queries=("Sea pineapple farming",),
            ),
            LocalizedQuerySet(
                language="ja",
                academic_queries=("マボヤ 養殖",),
                book_queries=("ホヤ 種苗 生産",),
                web_queries=("マボヤ 養殖 技術",),
            ),
            LocalizedQuerySet(
                language="de",
                academic_queries=("Seescheide Aquakultur",),
                book_queries=("Seescheide Handbuch",),
                web_queries=("Seescheide Zucht",),
            ),
        ),
        inclusion_criteria=(),
        exclusion_criteria=(),
        source_budget=source_budget,
        reserve_budget=1,
        brief_hash="0" * 64,
        planning_mode="llm",
    )


def test_shortlist_by_cosine_takes_max_of_default_and_localized_score() -> None:
    sources = deduplicate(
        (
            candidate(
                "Sea coastal survey notes",
                "https://en.example.org/1",
                language="en",
                abstract_or_snippet="General sea coastal tide survey notes.",
            ),
            candidate(
                "Freshwater pond gravel filter",
                "https://en.example.org/2",
                language="en",
                abstract_or_snippet="Indoor freshwater gravel filter maintenance.",
            ),
            candidate(
                "マボヤ 養殖 技術",
                "https://ja.example.org/1",
                language="ja",
                abstract_or_snippet="ホヤ 種苗 生産 養殖 マボヤ",
            ),
        )
    )
    shortlist = shortlist_by_cosine(
        FakeEmbeddingEngine(),
        "Sea pineapple aquaculture",
        sources,
        1,
        localized_queries={"ja": "マボヤ 養殖 種苗 生産"},
    )
    assert len(shortlist) == 1
    assert shortlist[0].source.language == "ja"
    assert shortlist[0].cosine_score > 0.5


def _multilingual_candidates() -> tuple[DiscoveredCandidate, ...]:
    return (
        candidate(
            "Sea coastal survey notes",
            "https://en.example.org/1",
            language="en",
            abstract_or_snippet="General sea coastal tide survey notes.",
        ),
        candidate(
            "マボヤ 養殖 技術",
            "https://ja.example.org/1",
            language="ja",
            abstract_or_snippet="ホヤ 種苗 生産 養殖 マボヤ",
        ),
    )


def test_build_plan_uses_localized_query_sets_for_non_prompt_languages(tmp_path: Path) -> None:
    spy = SpyFakeEmbeddingEngine()
    adapters = PlannerAdapters(
        llm=FakeLlmGateway(reachable=False),
        engine=spy,
        locator=ListLocator(lambda _doi: ()),
        http=OfflineHttpClient(),
    )
    request = AcquisitionPlanRequest(
        brief=_multilingual_brief(source_budget=1),
        harvest_batch=HarvestBatch(
            topic_slug="sea-pineapple",
            candidates=_multilingual_candidates(),
            provider_statuses=(),
        ),
    )
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        write_section(
            context,
            "ranking",
            RankingSettings(
                shortlist_factor=1, min_semantic_score=0.0, fallback_min_semantic_score=0.0
            ),
        )
        plan = build_plan(context, request, adapters)
    assert len(plan.items) == 1
    assert plan.items[0].language == "ja"
    assert len(spy.query_batches) == 1
    assert len(spy.query_batches[0]) == 2
    assert "マボヤ 養殖" in spy.query_batches[0][1]


def _enrichment_batch_candidates() -> tuple[DiscoveredCandidate, ...]:
    return (
        candidate(
            "Sea pineapple aquaculture methods",
            "https://pub.example.org/on1",
            doi="10.1000/on1",
            abstract_or_snippet="Sea pineapple Halocynthia roretzi aquaculture.",
        ),
        candidate(
            "Halocynthia roretzi sea pineapple farming",
            "https://pub.example.org/on2",
            doi="10.1000/on2",
            abstract_or_snippet="Marine sea pineapple aquaculture review.",
        ),
        candidate(
            "Medieval cheese recipes",
            "https://pub.example.org/off1",
            doi="10.1000/off1",
            abstract_or_snippet="Normandy dairy traditions.",
        ),
        candidate(
            "Quantum lattice topology",
            "https://pub.example.org/off2",
            doi="10.1000/off2",
            abstract_or_snippet="Gauge field theory notes.",
        ),
        candidate(
            "Victorian railway timetables",
            "https://pub.example.org/off3",
            doi="10.1000/off3",
            abstract_or_snippet="Steam locomotive schedules.",
        ),
    )


def test_build_plan_enriches_only_shortlisted_candidates(tmp_path: Path) -> None:
    locator = ListLocator(lambda doi: (f"https://oa.example.org/{doi}.pdf",))
    adapters = PlannerAdapters(
        llm=FakeLlmGateway(reachable=False),
        engine=FakeEmbeddingEngine(),
        locator=locator,
        http=OfflineHttpClient(),
    )
    request = AcquisitionPlanRequest(
        brief=_multilingual_brief(source_budget=2),
        harvest_batch=HarvestBatch(
            topic_slug="sea-pineapple",
            candidates=_enrichment_batch_candidates(),
            provider_statuses=(),
        ),
    )
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        write_section(
            context,
            "ranking",
            RankingSettings(
                shortlist_factor=1, min_semantic_score=0.0, fallback_min_semantic_score=0.0
            ),
        )
        plan = build_plan(context, request, adapters)
    assert len(plan.items) == 2
    assert set(locator.calls) == {"10.1000/on1", "10.1000/on2"}
    assert len(locator.calls) == 2
