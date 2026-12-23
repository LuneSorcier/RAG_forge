from collections.abc import Mapping
from dataclasses import dataclass

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import LanguageCode
from m03_llm_gateway.contracts import LlmGateway, LlmInvalidOutput, LlmUnavailable
from m05_query_planner.contracts import (
    MODULE_ID,
    LocalizedQuerySet,
    QueryRepair,
    QuerySetDraft,
)
from m05_query_planner.languages import resolve_language_code
from m05_query_planner.prompts import build_repair_request
from m05_query_planner.queries import build_fallback_query_set, validate_query_set


@dataclass(frozen=True)
class QuerySetPlan:
    trimmed_prompt: str
    canonical_title: str
    prompt_language: LanguageCode
    chosen_languages: tuple[LanguageCode, ...]
    native_labels: Mapping[LanguageCode, str]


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
    plan: QuerySetPlan,
    failed_languages: tuple[tuple[LanguageCode, str], ...],
) -> dict[LanguageCode, QuerySetDraft]:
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
            build_repair_request(
                plan.trimmed_prompt, plan.canonical_title, failed_languages, plan.native_labels
            ),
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
    plan: QuerySetPlan,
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
            {"language": lang, "reason": final_reason, "prompt_language": plan.prompt_language},
        )
        if lang == plan.prompt_language:
            valid_sets[lang] = build_fallback_query_set(lang, plan.trimmed_prompt)
            context.logger.event(
                MODULE_ID,
                "INFO",
                "prompt_language_fallback_filled",
                {"language": lang},
            )
    return tuple(valid_sets[lang] for lang in plan.chosen_languages if lang in valid_sets)


def _log_rejections(context: RuntimeContext, failure_reasons: dict[LanguageCode, str]) -> None:
    for lang, reason in failure_reasons.items():
        context.logger.event(
            MODULE_ID, "WARNING", "query_set_rejected", {"language": lang, "reason": reason}
        )


def settle_query_sets(
    context: RuntimeContext,
    llm: LlmGateway,
    drafts: tuple[QuerySetDraft, ...],
    plan: QuerySetPlan,
) -> tuple[LocalizedQuerySet, ...]:
    valid_sets, failure_reasons = _validate_chosen_sets(
        plan.chosen_languages, _index_draft_sets(drafts)
    )
    _log_rejections(context, failure_reasons)
    repaired_map = (
        _attempt_repair(context, llm, plan, tuple(failure_reasons.items()))
        if failure_reasons
        else {}
    )
    return _finalize_query_sets(context, plan, (valid_sets, failure_reasons, repaired_map))
