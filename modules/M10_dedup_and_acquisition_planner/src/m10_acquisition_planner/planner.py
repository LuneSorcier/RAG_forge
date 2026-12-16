from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import CanonicalSourceId, LanguageCode
from m05_query_planner.contracts import SemanticResearchBrief
from m10_acquisition_planner.contracts import (
    MODULE_ID,
    PLAN_VERSION,
    AcquisitionPlan,
    AcquisitionPlanRequest,
    PlannedSourceItem,
    PlannerAdapters,
    RankingMode,
    RankingSettings,
)
from m10_acquisition_planner.enrichment import enrich_open_links
from m10_acquisition_planner.merging import MergedSource, deduplicate
from m10_acquisition_planner.scoring import CosineScored, score_with_llm, shortlist_by_cosine
from m10_acquisition_planner.selection import (
    choose_slots,
    combine_scores,
    rank_sources,
    to_planned_item,
)


def _log_plan(context: RuntimeContext, plan: AcquisitionPlan, candidate_count: int) -> None:
    context.logger.event(
        MODULE_ID,
        "INFO",
        "acquisition_plan_built",
        {
            "topic_slug": plan.topic_slug,
            "candidates": candidate_count,
            "unique_sources": candidate_count - plan.deduplicated_removed_count,
            "ranking_mode": plan.ranking_mode,
            "primary": sum(1 for item in plan.items if item.role == "primary"),
            "reserve": sum(1 for item in plan.items if item.role == "reserve"),
        },
    )


def _query_and_anchors(brief: SemanticResearchBrief) -> tuple[str, tuple[str, ...]]:
    if brief.planning_mode == "deterministic_fallback":
        return brief.canonical_title, (brief.canonical_title,)
    parts = (brief.canonical_title, *brief.core_themes)
    return "\n".join(parts), parts


def _localized_query_map(
    brief: SemanticResearchBrief, *, include_prompt_language: bool = False
) -> dict[LanguageCode, str]:
    if brief.planning_mode == "deterministic_fallback":
        return {}
    localized: dict[LanguageCode, str] = {}
    for query_set in brief.query_sets:
        if not include_prompt_language and query_set.language == brief.prompt_language:
            continue
        queries = (
            *query_set.academic_queries,
            *query_set.book_queries,
            *query_set.web_queries,
        )
        joined = "\n".join(
            dict.fromkeys(cleaned for query in queries if (cleaned := query.strip()))
        )
        if joined:
            localized[query_set.language] = joined
    return localized


def _enrich_shortlist(
    context: RuntimeContext,
    shortlist: tuple[CosineScored, ...],
    adapters: PlannerAdapters,
) -> tuple[CosineScored, ...]:
    enriched = enrich_open_links(
        context,
        tuple(item.source for item in shortlist),
        adapters.locator,
        adapters.http,
    )
    return tuple(
        item.model_copy(update={"source": source})
        for item, source in zip(shortlist, enriched, strict=True)
    )


def _rank_items(
    context: RuntimeContext,
    brief: SemanticResearchBrief,
    sources: tuple[MergedSource, ...],
    adapters: PlannerAdapters,
) -> tuple[RankingMode, tuple[PlannedSourceItem, ...]]:
    settings = context.section("ranking", RankingSettings)
    query_text, anchor_texts = _query_and_anchors(brief)
    shortlist = shortlist_by_cosine(
        adapters.engine,
        query_text,
        sources,
        brief.source_budget * settings.shortlist_factor,
        localized_queries=_localized_query_map(brief),
    )
    context.cancel.raise_if_cancelled()
    shortlist = _enrich_shortlist(context, shortlist, adapters)
    context.cancel.raise_if_cancelled()
    topic = (brief.canonical_title, brief.core_themes)
    verdicts = score_with_llm(context, adapters.llm, topic, shortlist, settings.llm_batch_size)
    ranking_mode: RankingMode = "embedding_only" if verdicts is None else "embedding_plus_llm"
    min_score = (
        settings.fallback_min_semantic_score
        if ranking_mode == "embedding_only"
        else settings.min_semantic_score
    )
    ranked = rank_sources(
        combine_scores(shortlist, verdicts, anchor_texts=anchor_texts),
        min_score,
    )
    slots = choose_slots(
        ranked, brief.source_budget, brief.reserve_budget, settings.max_language_share
    )
    items = tuple(
        to_planned_item(rank, item, role) for rank, (item, role) in enumerate(slots, start=1)
    )
    return ranking_mode, items


def build_plan(
    context: RuntimeContext,
    request: AcquisitionPlanRequest,
    adapters: PlannerAdapters,
) -> AcquisitionPlan:
    brief = request.brief
    candidates = request.harvest_batch.candidates
    unique = deduplicate(candidates)
    excluded = frozenset(request.excluded_canonical_ids)
    kept = tuple(item for item in unique if item.canonical_id not in excluded)
    context.cancel.raise_if_cancelled()
    ranking_mode, items = _rank_items(context, brief, kept, adapters)
    plan = AcquisitionPlan(
        plan_version=PLAN_VERSION,
        topic_slug=brief.topic_slug,
        canonical_title=brief.canonical_title,
        core_themes=brief.core_themes,
        source_budget=brief.source_budget,
        reserve_budget=brief.reserve_budget,
        deduplicated_removed_count=len(candidates) - len(unique),
        ranking_mode=ranking_mode,
        items=items,
        localized_topic_queries=_localized_query_map(brief, include_prompt_language=True),
    )
    _log_plan(context, plan, len(candidates))
    return plan


def apply_operator_selection(
    plan: AcquisitionPlan, included_ids: tuple[CanonicalSourceId, ...]
) -> AcquisitionPlan:
    keep = frozenset(included_ids)
    items = tuple(
        item.model_copy(update={"included": item.canonical_id in keep}) for item in plan.items
    )
    return plan.model_copy(update={"items": items})


def plan_to_json(plan: AcquisitionPlan) -> str:
    return plan.model_dump_json(indent=2)


def plan_from_json(text: str) -> AcquisitionPlan:
    return AcquisitionPlan.model_validate_json(text)
