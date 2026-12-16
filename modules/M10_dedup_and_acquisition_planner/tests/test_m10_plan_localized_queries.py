import json
from pathlib import Path

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.api import FakeLlmGateway
from m04_embeddings.api import FakeEmbeddingEngine
from m05_query_planner.contracts import LocalizedQuerySet, SemanticResearchBrief
from m06_harvest_core.contracts import HarvestBatch
from m10_acquisition_planner.contracts import (
    AcquisitionPlanRequest,
    PlannerAdapters,
    RankingSettings,
)
from m10_acquisition_planner.planner import build_plan, plan_from_json, plan_to_json
from m10_acquisition_planner.selftest.builders import ListLocator, candidate
from m10_acquisition_planner.selftest.fakes import OfflineHttpClient


def _brief(*, fallback: bool) -> SemanticResearchBrief:
    return SemanticResearchBrief(
        topic_slug="sea-pineapple",
        canonical_title="Sea pineapple aquaculture",
        subject_domain="marine biology",
        prompt_language="en",
        core_themes=("Halocynthia roretzi",),
        sub_questions=(),
        query_sets=(
            LocalizedQuerySet(
                language="en",
                academic_queries=("Sea pineapple aquaculture",),
                book_queries=("Halocynthia roretzi handbook",),
                web_queries=("Sea pineapple farming",),
            ),
            LocalizedQuerySet(
                language="ja",
                academic_queries=("マボヤ 養殖",),
                book_queries=("ホヤ 種苗",),
                web_queries=("マボヤ 養殖",),
            ),
        ),
        inclusion_criteria=(),
        exclusion_criteria=(),
        source_budget=1,
        reserve_budget=1,
        brief_hash="0" * 64,
        planning_mode="deterministic_fallback" if fallback else "llm",
    )


def test_build_plan_persists_localized_queries_and_supports_legacy_json(tmp_path: Path) -> None:
    cand = candidate(
        "Sea pineapple aquaculture review",
        "https://example.org/paper.pdf",
        abstract_or_snippet="Sea pineapple aquaculture Halocynthia roretzi.",
        language="en",
    )
    adapters = PlannerAdapters(
        llm=FakeLlmGateway(reachable=False),
        engine=FakeEmbeddingEngine(),
        locator=ListLocator(lambda _doi: ()),
        http=OfflineHttpClient(),
    )
    batch = HarvestBatch(topic_slug="sea-pineapple", candidates=(cand,), provider_statuses=())
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        write_section(ctx, "ranking", RankingSettings(fallback_min_semantic_score=0.0))
        llm_plan = build_plan(
            ctx,
            AcquisitionPlanRequest(brief=_brief(fallback=False), harvest_batch=batch),
            adapters,
        )
        fb_plan = build_plan(
            ctx,
            AcquisitionPlanRequest(brief=_brief(fallback=True), harvest_batch=batch),
            adapters,
        )

    assert "マボヤ 養殖" in llm_plan.localized_topic_queries["ja"]
    assert "ホヤ 種苗" in llm_plan.localized_topic_queries["ja"]
    assert "Sea pineapple aquaculture" in llm_plan.localized_topic_queries["en"]
    reloaded = plan_from_json(plan_to_json(llm_plan))
    assert reloaded.localized_topic_queries == llm_plan.localized_topic_queries
    assert fb_plan.localized_topic_queries == {}

    legacy_payload = json.loads(plan_to_json(llm_plan))
    legacy_payload.pop("localized_topic_queries")
    legacy_plan = plan_from_json(json.dumps(legacy_payload))
    assert legacy_plan.localized_topic_queries == {}
