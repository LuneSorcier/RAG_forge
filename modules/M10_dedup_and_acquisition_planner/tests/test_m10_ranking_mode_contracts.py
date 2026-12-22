import pytest
from pydantic import ValidationError

from m02_runtime.contracts import CanonicalSourceId
from m10_acquisition_planner.api import plan_from_json, plan_to_json
from m10_acquisition_planner.contracts import (
    AcquisitionPlan,
    PlannedSourceItem,
    RankingMode,
)


def _planned_item(rank: int, llm_score: float | None) -> PlannedSourceItem:
    return PlannedSourceItem(
        canonical_id=CanonicalSourceId(f"url:{rank:016d}"),
        rank=rank,
        role="primary",
        included=True,
        source_kind="academic_paper",
        title=f"Source {rank}",
        authors=("Author",),
        publication_year=2024,
        doi=None,
        isbn=None,
        arxiv_id=None,
        license_label=None,
        download_links=(),
        discovered_by_providers=("openalex",),
        language="en",
        language_from_record=True,
        cosine_score=0.8,
        llm_score=llm_score,
        semantic_score=0.8,
        relevance_rationale="ok",
    )


def _make_plan(ranking_mode: RankingMode, items: tuple[PlannedSourceItem, ...]) -> AcquisitionPlan:
    return AcquisitionPlan(
        plan_version=1,
        topic_slug="sociocracy",
        canonical_title="Sociocracy",
        core_themes=("sociocracy",),
        source_budget=2,
        reserve_budget=1,
        deduplicated_removed_count=0,
        ranking_mode=ranking_mode,
        items=items,
    )


def test_acquisition_plan_validates_all_three_ranking_modes() -> None:
    scored = _planned_item(1, 0.9)
    unscored = _planned_item(2, None)

    assert _make_plan("embedding_plus_llm", (scored,)).ranking_mode == "embedding_plus_llm"
    assert _make_plan("embedding_plus_llm", ()).items == ()
    assert _make_plan("embedding_only", (unscored,)).ranking_mode == "embedding_only"
    assert _make_plan("embedding_only", ()).items == ()

    hybrid = _make_plan("hybrid_partial", (scored, unscored))
    assert plan_from_json(plan_to_json(hybrid)) == hybrid
    assert _make_plan("hybrid_partial", (scored,)).ranking_mode == "hybrid_partial"

    with pytest.raises(ValidationError):
        _make_plan("embedding_plus_llm", (scored, unscored))
    with pytest.raises(ValidationError):
        _make_plan("embedding_only", (scored,))
    with pytest.raises(ValidationError):
        _make_plan("hybrid_partial", ())
    with pytest.raises(ValidationError):
        _make_plan("hybrid_partial", (unscored,))
