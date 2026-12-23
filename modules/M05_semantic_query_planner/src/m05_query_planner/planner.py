from dataclasses import dataclass

from m02_runtime.api import RuntimeContext, slugify
from m02_runtime.contracts import DEPTH_BUDGETS, DepthProfileName, LanguageCode
from m03_llm_gateway.contracts import LlmGateway, LlmInvalidOutput, LlmUnavailable
from m05_query_planner.brief_assembly import (
    DEFAULT_SUBJECT_DOMAIN,
    BriefContent,
    assemble_brief,
    build_fallback_brief,
    clean_anchors,
    clean_canonical_works,
)
from m05_query_planner.contracts import (
    MODULE_ID,
    BriefDraft,
    BriefSettings,
    EmptyPrompt,
    InterlanguageResolver,
    LocalizedQuerySet,
    ResearchPromptInput,
    SemanticResearchBrief,
)
from m05_query_planner.interlanguage import anchor_query_sets, resolve_native_labels
from m05_query_planner.languages import (
    always_kept_languages,
    dedupe_language_codes,
    detect_prompt_language,
    resolve_prompt_language,
    select_search_languages,
)
from m05_query_planner.prompts import build_brief_request
from m05_query_planner.queries import dedupe_clean_strings
from m05_query_planner.query_sets import QuerySetPlan, settle_query_sets


def _log_brief_planned(context: RuntimeContext, brief: SemanticResearchBrief) -> None:
    context.logger.event(
        MODULE_ID,
        "INFO",
        "brief_planned",
        {
            "topic_slug": brief.topic_slug,
            "prompt_language": brief.prompt_language,
            "planning_mode": brief.planning_mode,
            "language_count": len(brief.query_sets),
            "source_budget": brief.source_budget,
            "reserve_budget": brief.reserve_budget,
            "brief_hash": brief.brief_hash,
            "domain_profile": brief.domain_profile,
            "mandatory_anchor_count": len(brief.mandatory_anchors),
            "canonical_work_count": len(brief.canonical_works),
        },
    )


@dataclass(frozen=True)
class _SettledDraft:
    draft: BriefDraft
    canonical_title: str
    prompt_language: LanguageCode
    query_sets: tuple[LocalizedQuerySet, ...]
    mandatory_anchors: tuple[str, ...]


@dataclass(frozen=True)
class _PlanInputs:
    trimmed_prompt: str
    topic_slug: str
    depth_profile: DepthProfileName
    setting_order: tuple[LanguageCode, ...]
    keep_count: int
    default_language: LanguageCode


def _request_brief_draft(
    context: RuntimeContext,
    llm: LlmGateway,
    inputs: _PlanInputs,
) -> BriefDraft | None:
    hint_lang = detect_prompt_language(inputs.trimmed_prompt, inputs.default_language)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "brief_planning_started",
        {
            "topic_slug": inputs.topic_slug,
            "depth_profile": inputs.depth_profile,
            "keep_count": inputs.keep_count,
        },
    )
    try:
        return llm.complete(
            build_brief_request(
                inputs.trimmed_prompt,
                inputs.setting_order,
                inputs.keep_count,
                always_kept_languages(hint_lang),
            ),
            BriefDraft,
        ).value
    except (LlmUnavailable, LlmInvalidOutput) as err:
        context.logger.event(
            MODULE_ID,
            "WARNING",
            "brief_fallback_used",
            {"topic_slug": inputs.topic_slug, "reason": type(err).__name__},
        )
        return None


def _build_llm_brief(settled: _SettledDraft, inputs: _PlanInputs) -> SemanticResearchBrief:
    draft = settled.draft
    source_budget, reserve_budget = DEPTH_BUDGETS[inputs.depth_profile]
    return assemble_brief(
        BriefContent(
            topic_slug=inputs.topic_slug,
            canonical_title=settled.canonical_title,
            subject_domain=draft.subject_domain.strip() or DEFAULT_SUBJECT_DOMAIN,
            prompt_language=settled.prompt_language,
            core_themes=dedupe_clean_strings(draft.core_themes),
            sub_questions=dedupe_clean_strings(draft.sub_questions),
            query_sets=settled.query_sets,
            inclusion_criteria=dedupe_clean_strings(draft.inclusion_criteria),
            exclusion_criteria=dedupe_clean_strings(draft.exclusion_criteria),
            source_budget=source_budget,
            reserve_budget=reserve_budget,
            mandatory_anchors=settled.mandatory_anchors,
            canonical_works=clean_canonical_works(draft.canonical_works),
            key_entities_and_hubs=dedupe_clean_strings(draft.key_entities_and_hubs),
            disambiguation_exclusions=dedupe_clean_strings(draft.disambiguation_exclusions),
            domain_profile=draft.domain_profile,
        ),
        "llm",
    )


def _plan_from_draft(
    context: RuntimeContext,
    llm: LlmGateway,
    draft: BriefDraft,
    inputs: _PlanInputs,
    resolver: InterlanguageResolver | None,
) -> SemanticResearchBrief:
    prompt_language = resolve_prompt_language(
        draft.prompt_language, inputs.trimmed_prompt, inputs.default_language
    )
    chosen_languages = select_search_languages(
        prompt_language, inputs.setting_order, draft.language_order, inputs.keep_count
    )
    canonical_title = draft.canonical_title.strip() or inputs.trimmed_prompt
    anchors = clean_anchors(draft.mandatory_anchors)
    labels = resolve_native_labels(context, resolver, anchors, chosen_languages)
    query_sets = settle_query_sets(
        context,
        llm,
        draft.query_sets,
        QuerySetPlan(
            trimmed_prompt=inputs.trimmed_prompt,
            canonical_title=canonical_title,
            prompt_language=prompt_language,
            chosen_languages=chosen_languages,
            native_labels=labels,
        ),
    )
    settled = _SettledDraft(
        draft=draft,
        canonical_title=canonical_title,
        prompt_language=prompt_language,
        query_sets=anchor_query_sets(query_sets, labels),
        mandatory_anchors=dedupe_clean_strings((*anchors, labels.get(prompt_language, ""))),
    )
    return _build_llm_brief(settled, inputs)


def plan_brief(
    context: RuntimeContext,
    request: ResearchPromptInput,
    llm: LlmGateway,
    interlanguage_resolver: InterlanguageResolver | None = None,
) -> SemanticResearchBrief:
    trimmed_prompt = request.prompt_text.strip()
    if not trimmed_prompt:
        context.logger.event(MODULE_ID, "WARNING", "brief_empty_prompt", {})
        raise EmptyPrompt
    context.cancel.raise_if_cancelled()
    settings = context.section("brief", BriefSettings)
    inputs = _PlanInputs(
        trimmed_prompt=trimmed_prompt,
        topic_slug=slugify(trimmed_prompt),
        depth_profile=request.depth_profile,
        setting_order=dedupe_language_codes(
            request.search_languages
            if request.search_languages is not None
            else settings.search_languages
        ),
        keep_count=settings.languages_per_profile[request.depth_profile],
        default_language=settings.default_prompt_language,
    )
    draft = _request_brief_draft(context, llm, inputs)
    if draft is None:
        brief = build_fallback_brief(
            inputs.trimmed_prompt, inputs.topic_slug, inputs.depth_profile, inputs.default_language
        )
    else:
        brief = _plan_from_draft(context, llm, draft, inputs, interlanguage_resolver)
    _log_brief_planned(context, brief)
    return brief
