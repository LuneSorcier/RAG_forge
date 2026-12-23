import math
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import CanonicalSourceId, LanguageCode, RuntimeOpenRequest, SourceKind
from m04_embeddings.api import FakeEmbeddingEngine
from m05_query_planner.contracts import SemanticResearchBrief
from m06_harvest_core.contracts import DiscoveredCandidate, HarvestBatch
from m10_acquisition_planner.api import build_plan
from m10_acquisition_planner.contracts import (
    AcquisitionPlanRequest,
    PlannerAdapters,
    RankingSettings,
)
from m10_acquisition_planner.merging import MergedSource
from m10_acquisition_planner.scoring import CosineScored
from m10_acquisition_planner.selection import RankedSource, choose_slots
from m10_acquisition_planner.selftest.fakes import (
    MappedOpenAccessLocator,
    OfflineHttpClient,
    TitleScoringLlm,
)


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def _ranked_item(
    identifier: str,
    score: float,
    source_kind: SourceKind,
    language: LanguageCode | None = "en",
) -> RankedSource:
    source = MergedSource(
        canonical_id=CanonicalSourceId(f"url:{identifier}"),
        priority_rank=1 if source_kind == "academic_paper" else 8,
        source_kind=source_kind,
        title=f"Title {identifier}",
        snippet="Sociocracy governance study",
        authors=("Author",),
        publication_year=2021,
        doi=None,
        isbn=None,
        arxiv_id=None,
        license_label=None,
        download_links=(),
        providers=("openalex",) if source_kind == "academic_paper" else ("google_books",),
        language=language,
        language_from_record=language is not None,
    )
    return RankedSource(
        scored=CosineScored(source=source, cosine_score=score),
        llm_score=score,
        semantic_score=score,
        rationale="relevant",
    )


def _book_or_paper_candidate(
    title: str,
    url: str,
    source_kind: SourceKind,
    language: LanguageCode,
) -> DiscoveredCandidate:
    return DiscoveredCandidate(
        provider_name="openalex" if source_kind == "academic_paper" else "google_books",
        provider_priority_rank=1 if source_kind == "academic_paper" else 10,
        source_kind=source_kind,
        title=title,
        authors=("Author",),
        publication_year=2020,
        doi=None,
        isbn=None,
        arxiv_id=None,
        landing_url=url,
        open_download_urls=(),
        abstract_or_snippet="Sociocracy consent governance study",
        license_label=None,
        language=language,
        language_from_record=True,
    )


def test_ranking_settings_min_book_share_default_and_validation() -> None:
    assert RankingSettings().min_book_share == 0.15
    assert RankingSettings(min_book_share=0.0).min_book_share == 0.0
    assert RankingSettings(min_book_share=1.0).min_book_share == 1.0
    for invalid in (-0.01, 1.01, math.nan, True, False):
        with pytest.raises(ValidationError):
            RankingSettings.model_validate({"min_book_share": invalid})


def test_choose_slots_defaults_min_book_share_to_zero() -> None:
    ranked = (
        _ranked_item("p1", 0.95, "academic_paper"),
        _ranked_item("p2", 0.94, "academic_paper"),
        _ranked_item("p3", 0.93, "academic_paper"),
        _ranked_item("p4", 0.92, "academic_paper"),
        _ranked_item("b1", 0.70, "book"),
        _ranked_item("b2", 0.69, "book"),
    )
    slots = choose_slots(ranked, source_budget=4, reserve_budget=2, max_language_share=1.0)
    primaries = [item for item, role in slots if role == "primary"]
    assert all(item.scored.source.source_kind == "academic_paper" for item in primaries)
    assert len(slots) == 6


def test_choose_slots_reserves_ceil_books_while_honoring_language_share() -> None:
    en_papers = tuple(
        _ranked_item(f"en-p{idx}", 0.99 - 0.01 * idx, "academic_paper", "en") for idx in range(8)
    )
    ja_papers = tuple(
        _ranked_item(f"ja-p{idx}", 0.88 - 0.01 * idx, "academic_paper", "ja") for idx in range(6)
    )
    en_books = (
        _ranked_item("en-b1", 0.72, "book", "en"),
        _ranked_item("en-b2", 0.71, "book", "en"),
    )
    ranked = (*en_papers, *ja_papers, *en_books)
    slots = choose_slots(
        ranked,
        source_budget=10,
        reserve_budget=3,
        max_language_share=0.5,
        min_book_share=0.15,
    )
    primaries = [item for item, role in slots if role == "primary"]
    assert len(primaries) == 10
    assert sum(1 for item in primaries if item.scored.source.source_kind == "book") == 2
    assert sum(1 for item in primaries if item.scored.source.language == "en") == 5
    assert sum(1 for item in primaries if item.scored.source.language == "ja") == 5
    scores = [item.semantic_score for item in primaries]
    assert scores == sorted(scores, reverse=True)


def test_choose_slots_caps_book_reservation_at_max_language_share() -> None:
    en_books = tuple(
        _ranked_item(f"en-b{idx}", 0.95 - 0.01 * idx, "book", "en") for idx in range(6)
    )
    ja_papers = tuple(
        _ranked_item(f"ja-p{idx}", 0.80 - 0.01 * idx, "academic_paper", "ja") for idx in range(4)
    )
    de_papers = tuple(
        _ranked_item(f"de-p{idx}", 0.75 - 0.01 * idx, "academic_paper", "de") for idx in range(4)
    )
    slots = choose_slots(
        (*en_books, *ja_papers, *de_papers),
        source_budget=10,
        reserve_budget=2,
        max_language_share=0.4,
        min_book_share=0.6,
    )
    primaries = [item for item, role in slots if role == "primary"]
    assert len(primaries) == 10
    assert sum(1 for item in primaries if item.scored.source.language == "en") == 4
    assert sum(1 for item in primaries if item.scored.source.source_kind == "book") == 4
    assert sum(1 for item in primaries if item.scored.source.language == "ja") == 4
    assert sum(1 for item in primaries if item.scored.source.language == "de") == 2


def _sociocracy_brief() -> SemanticResearchBrief:
    return SemanticResearchBrief(
        topic_slug="sociocracy",
        canonical_title="Sociocracy",
        subject_domain="governance",
        prompt_language="en",
        core_themes=("sociocracy", "consent governance"),
        sub_questions=(),
        query_sets=(),
        inclusion_criteria=(),
        exclusion_criteria=(),
        source_budget=10,
        reserve_budget=4,
        brief_hash="0" * 64,
        planning_mode="llm",
    )


def _sociocracy_candidates_and_scores() -> tuple[tuple[DiscoveredCandidate, ...], dict[str, float]]:
    en_papers = tuple(
        _book_or_paper_candidate(
            f"Sociocracy paper {idx}", f"https://paper.org/{idx}", "academic_paper", "en"
        )
        for idx in range(6)
    )
    ja_papers = tuple(
        _book_or_paper_candidate(
            f"Sociocracy ja paper {idx}", f"https://ja.org/{idx}", "academic_paper", "ja"
        )
        for idx in range(6)
    )
    en_books = tuple(
        _book_or_paper_candidate(
            f"Sociocracy canonical book {idx}", f"https://books.org/{idx}", "book", "en"
        )
        for idx in range(3)
    )
    scores = (
        {item.title: 0.95 for item in en_papers}
        | {item.title: 0.85 for item in ja_papers}
        | {item.title: 0.65 for item in en_books}
    )
    return (*en_papers, *ja_papers, *en_books), scores


def test_choose_slots_handles_zero_and_fewer_books_than_quota() -> None:
    papers = tuple(_ranked_item(f"p{idx}", 0.9 - 0.01 * idx, "academic_paper") for idx in range(5))
    no_books = choose_slots(
        papers, source_budget=4, reserve_budget=1, max_language_share=1.0, min_book_share=0.5
    )
    assert len([item for item, role in no_books if role == "primary"]) == 4
    one_book = (*papers, _ranked_item("b1", 0.6, "book"))
    with_one = choose_slots(
        one_book, source_budget=4, reserve_budget=2, max_language_share=1.0, min_book_share=0.5
    )
    primaries = [item for item, role in with_one if role == "primary"]
    assert sum(1 for item in primaries if item.scored.source.source_kind == "book") == 1


def test_build_plan_preserves_book_quota_end_to_end(context: RuntimeContext) -> None:
    write_section(
        context,
        "ranking",
        RankingSettings(min_semantic_score=0.35, max_language_share=0.5, min_book_share=0.20),
    )
    candidates, scores = _sociocracy_candidates_and_scores()
    adapters = PlannerAdapters(
        llm=TitleScoringLlm(scores),
        engine=FakeEmbeddingEngine(),
        locator=MappedOpenAccessLocator({}),
        http=OfflineHttpClient(),
    )
    batch = HarvestBatch(topic_slug="sociocracy", candidates=candidates, provider_statuses=())
    request = AcquisitionPlanRequest(brief=_sociocracy_brief(), harvest_batch=batch)
    plan = build_plan(context, request, adapters)
    primaries = [item for item in plan.items if item.role == "primary"]
    assert len(primaries) == 10
    assert sum(1 for item in primaries if item.source_kind == "book") >= 2
    assert sum(1 for item in primaries if item.language == "en") <= 5
