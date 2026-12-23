import hashlib
import json
from dataclasses import dataclass

from m02_runtime.contracts import DEPTH_BUDGETS, DepthProfileName, LanguageCode
from m05_query_planner.contracts import (
    CanonicalWorkHint,
    DomainProfile,
    LocalizedQuerySet,
    PlanningMode,
    SemanticResearchBrief,
)
from m05_query_planner.languages import detect_prompt_language
from m05_query_planner.queries import (
    build_fallback_query_set,
    dedupe_clean_strings,
    extract_fallback_themes,
)
from m05_query_planner.script_purity import mixed_script_token

DEFAULT_SUBJECT_DOMAIN: str = "general"


@dataclass(frozen=True)
class BriefContent:
    topic_slug: str
    canonical_title: str
    subject_domain: str
    prompt_language: LanguageCode
    core_themes: tuple[str, ...]
    sub_questions: tuple[str, ...]
    query_sets: tuple[LocalizedQuerySet, ...]
    inclusion_criteria: tuple[str, ...]
    exclusion_criteria: tuple[str, ...]
    source_budget: int
    reserve_budget: int
    mandatory_anchors: tuple[str, ...] = ()
    canonical_works: tuple[CanonicalWorkHint, ...] = ()
    key_entities_and_hubs: tuple[str, ...] = ()
    disambiguation_exclusions: tuple[str, ...] = ()
    domain_profile: DomainProfile = "general"


def clean_anchors(anchors: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(
        anchor for anchor in dedupe_clean_strings(anchors) if mixed_script_token(anchor) is None
    )


def clean_canonical_works(works: tuple[CanonicalWorkHint, ...]) -> tuple[CanonicalWorkHint, ...]:
    by_title: dict[str, CanonicalWorkHint] = {}
    for work in works:
        title = work.title.strip()
        if title:
            cleaned = CanonicalWorkHint(
                title=title,
                authors=dedupe_clean_strings(work.authors),
                work_kind=work.work_kind,
                rationale=work.rationale.strip(),
            )
            by_title.setdefault(title.casefold(), cleaned)
    return tuple(by_title.values())


def compute_brief_hash(content: BriefContent) -> str:
    payload = {
        "topic_slug": content.topic_slug,
        "canonical_title": content.canonical_title,
        "subject_domain": content.subject_domain,
        "prompt_language": content.prompt_language,
        "core_themes": list(content.core_themes),
        "sub_questions": list(content.sub_questions),
        "query_sets": [item.model_dump(mode="json") for item in content.query_sets],
        "inclusion_criteria": list(content.inclusion_criteria),
        "exclusion_criteria": list(content.exclusion_criteria),
        "source_budget": content.source_budget,
        "reserve_budget": content.reserve_budget,
        "mandatory_anchors": list(content.mandatory_anchors),
        "canonical_works": [item.model_dump(mode="json") for item in content.canonical_works],
        "key_entities_and_hubs": list(content.key_entities_and_hubs),
        "disambiguation_exclusions": list(content.disambiguation_exclusions),
        "domain_profile": content.domain_profile,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def assemble_brief(content: BriefContent, planning_mode: PlanningMode) -> SemanticResearchBrief:
    return SemanticResearchBrief(
        topic_slug=content.topic_slug,
        canonical_title=content.canonical_title,
        subject_domain=content.subject_domain,
        prompt_language=content.prompt_language,
        core_themes=content.core_themes,
        sub_questions=content.sub_questions,
        query_sets=content.query_sets,
        inclusion_criteria=content.inclusion_criteria,
        exclusion_criteria=content.exclusion_criteria,
        source_budget=content.source_budget,
        reserve_budget=content.reserve_budget,
        brief_hash=compute_brief_hash(content),
        planning_mode=planning_mode,
        mandatory_anchors=content.mandatory_anchors,
        canonical_works=content.canonical_works,
        key_entities_and_hubs=content.key_entities_and_hubs,
        disambiguation_exclusions=content.disambiguation_exclusions,
        domain_profile=content.domain_profile,
    )


def build_fallback_brief(
    trimmed_prompt: str,
    topic_slug: str,
    depth_profile: DepthProfileName,
    default_language: LanguageCode,
) -> SemanticResearchBrief:
    prompt_language = detect_prompt_language(trimmed_prompt, default_language)
    source_budget, reserve_budget = DEPTH_BUDGETS[depth_profile]
    content = BriefContent(
        topic_slug=topic_slug,
        canonical_title=trimmed_prompt,
        subject_domain=DEFAULT_SUBJECT_DOMAIN,
        prompt_language=prompt_language,
        core_themes=extract_fallback_themes(trimmed_prompt),
        sub_questions=(),
        query_sets=(build_fallback_query_set(prompt_language, trimmed_prompt),),
        inclusion_criteria=(),
        exclusion_criteria=(),
        source_budget=source_budget,
        reserve_budget=reserve_budget,
    )
    return assemble_brief(content, "deterministic_fallback")
