from dataclasses import dataclass

from m02_runtime.api import RuntimeContext, slugify
from m02_runtime.contracts import DEPTH_BUDGETS, DepthProfileName, LanguageCode
from m03_llm_gateway.contracts import LlmGateway, LlmInvalidOutput, LlmUnavailable
from m05_query_planner.contracts import (
    BriefDraft,
    BriefSettings,
    EmptyPrompt,
    LocalizedQuerySet,
    QueryRepair,
    QuerySetDraft,
    ResearchPromptInput,
    SemanticResearchBrief,
)
from m05_query_planner.languages import (
    always_kept_languages,
    dedupe_language_codes,
    detect_prompt_language,
    resolve_language_code,
    resolve_prompt_language,
    select_search_languages,
)
from m05_query_planner.prompts import build_brief_request, build_repair_request
from m05_query_planner.queries import (
    DEFAULT_SUBJECT_DOMAIN,
    BriefContent,
    assemble_brief,
    build_fallback_brief,
    build_fallback_query_set,
    dedupe_clean_strings,
    validate_query_set,
)

MODULE_ID: str = "M05"


def _index_draft_sets(drafts: tuple[QuerySetDraft, ...]) -> dict[LanguageCode, QuerySetDraft]:
    indexed: dict[LanguageCode, QuerySetDraft] = {}
    for draft in drafts:
        code = resolve_language_code(draft.language)
        if code is None:
            continue
        if code not in indexed:
            indexed[code] = draft
            continue
        if (
            validate_query_set(code, indexed[code]).query_set is None
            and validate_query_set(code, draft).query_set is not None
        ):
            indexed[code] = draft
    return indexed


def _validate_chosen_sets(
    chosen_languages: tuple[LanguageCode, ...],
    draft_map: dict[LanguageCode, QuerySetDraft],
) -> tuple[dict[LanguageCode, LocalizedQuerySet], dict[LanguageCode, str]]:
    valid_sets: dict[LanguageCode, LocalizedQuerySet] = {}
    failure_reasons: dict[LanguageCode, str] = {}
    for lang in chosen_languages:
        validation = validate_query_set(lang, draft_map.get(lang))
        if validation.query_set is not None:
            valid_sets[lang] = validation.query_set
        elif validation.failure_reason is not None:
            failure_reasons[lang] = validation.failure_reason
    return (valid_sets, failure_reasons)


def _attempt_repair(
    context: RuntimeContext,
    llm: LlmGateway,
    request: tuple[str, str],
    failed_languages: tuple[tuple[LanguageCode, str], ...],
) -> dict[LanguageCode, QuerySetDraft]:
    trimmed_prompt, canonical_title = request
    context.cancel.raise_if_cancelled()
    context.logger.event(
        MODULE_ID,
        "INFO",
        "query_repair_requested",
        {
            "languages": ",".join(lang for lang, _ in failed_languages),
            "count": len(failed_languages),
        },
    )
    try:
        result = llm.complete(
            build_repair_request(trimmed_prompt, canonical_title, failed_languages),
            QueryRepair,
        )
    except (LlmUnavailable, LlmInvalidOutput) as err:
        context.logger.event(
            MODULE_ID,
            "WARNING",
            "query_repair_failed",
            {"reason": type(err).__name__},
        )
        return {}
    return _index_draft_sets(result.value.query_sets)


def _finalize_query_sets(
    context: RuntimeContext,
    chosen_languages: tuple[LanguageCode, ...],
    prompt_language: LanguageCode,
    trimmed_prompt: str,
    validation_state: tuple[
        dict[LanguageCode, LocalizedQuerySet],
        dict[LanguageCode, str],
        dict[LanguageCode, QuerySetDraft],
    ],
) -> tuple[LocalizedQuerySet, ...]:
    valid_sets, failure_reasons, repaired_map = validation_state
    for lang, reason in failure_reasons.items():
        repaired = validate_query_set(lang, repaired_map.get(lang))
        if repaired.query_set is not None:
            valid_sets[lang] = repaired.query_set
            context.logger.event(MODULE_ID, "INFO", "language_repaired", {"language": lang})
            continue
        final_reason = repaired.failure_reason or reason
        context.logger.event(
            MODULE_ID,
            "WARNING",
            "language_dropped",
            {"language": lang, "reason": final_reason, "prompt_language": prompt_language},
        )
        if lang == prompt_language:
            valid_sets[lang] = build_fallback_query_set(prompt_language, trimmed_prompt)
            context.logger.event(
                MODULE_ID,
                "INFO",
                "prompt_language_fallback_filled",
                {"language": lang},
            )
    return tuple(valid_sets[lang] for lang in chosen_languages if lang in valid_sets)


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
        },
    )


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


def _build_llm_brief(
    draft: BriefDraft,
    inputs: _PlanInputs,
    prompt_language: LanguageCode,
    query_sets: tuple[LocalizedQuerySet, ...],
) -> SemanticResearchBrief:
    source_budget, reserve_budget = DEPTH_BUDGETS[inputs.depth_profile]
    canonical_title = draft.canonical_title.strip() or inputs.trimmed_prompt
    return assemble_brief(
        BriefContent(
            topic_slug=inputs.topic_slug,
            canonical_title=canonical_title,
            subject_domain=draft.subject_domain.strip() or DEFAULT_SUBJECT_DOMAIN,
            prompt_language=prompt_language,
            core_themes=dedupe_clean_strings(draft.core_themes),
            sub_questions=dedupe_clean_strings(draft.sub_questions),
            query_sets=query_sets,
            inclusion_criteria=dedupe_clean_strings(draft.inclusion_criteria),
            exclusion_criteria=dedupe_clean_strings(draft.exclusion_criteria),
            source_budget=source_budget,
            reserve_budget=reserve_budget,
        ),
        "llm",
    )


def _plan_from_draft(
    context: RuntimeContext,
    llm: LlmGateway,
    draft: BriefDraft,
    inputs: _PlanInputs,
) -> SemanticResearchBrief:
    prompt_language = resolve_prompt_language(
        draft.prompt_language, inputs.trimmed_prompt, inputs.default_language
    )
    chosen_languages = select_search_languages(
        prompt_language, inputs.setting_order, draft.language_order, inputs.keep_count
    )
    canonical_title = draft.canonical_title.strip() or inputs.trimmed_prompt
    valid_sets, failure_reasons = _validate_chosen_sets(
        chosen_languages, _index_draft_sets(draft.query_sets)
    )
    repaired_map = (
        _attempt_repair(
            context, llm, (inputs.trimmed_prompt, canonical_title), tuple(failure_reasons.items())
        )
        if failure_reasons
        else {}
    )
    query_sets = _finalize_query_sets(
        context,
        chosen_languages,
        prompt_language,
        inputs.trimmed_prompt,
        (valid_sets, failure_reasons, repaired_map),
    )
    return _build_llm_brief(draft, inputs, prompt_language, query_sets)


def plan_brief(
    context: RuntimeContext,
    request: ResearchPromptInput,
    llm: LlmGateway,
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
        brief = _plan_from_draft(context, llm, draft, inputs)
    _log_brief_planned(context, brief)
    return brief
