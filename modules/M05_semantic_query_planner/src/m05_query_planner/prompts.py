from collections.abc import Mapping
from types import MappingProxyType

from m02_runtime.contracts import LANGUAGE_SCRIPT, LanguageCode
from m03_llm_gateway.contracts import CompletionRequest
from m05_query_planner.languages import JAPANESE_CODE

BRIEF_SYSTEM_PROMPT: str = (
    "You are a multilingual research query planner. "
    "Identify the prompt's ISO 639-1 language code from the supported languages, "
    "produce a concise canonical_title, subject_domain, core_themes, sub_questions, "
    "inclusion_criteria, and exclusion_criteria, rank candidate languages in language_order "
    "by how likely relevant literature exists in each language, and write native-language "
    "query_sets for the leading languages up to keep_count. "
    "Always include the always_kept languages first. "
    "Disambiguate ambiguous or colloquial terms with formal domain or scientific nomenclature "
    "or taxonomic binomials where applicable. "
    "Make core_themes concise high-signal domain terms, including formal scientific or "
    "technical names, to support downstream semantic ranking. "
    "For every language in query_sets, provide exactly 3 distinct non-empty academic_queries, "
    "3 book_queries, and 3 web_queries written natively in that language's own writing system. "
    "Never mix writing systems inside one word and never insert words from a third language. "
    "The 3 queries in each category form a 3-tier granularity spectrum: "
    "(1) a short core anchor of 1 to 3 words, the established native name of the topic; "
    "(2) a facet-specific query that keeps the native topic name and adds an applied, "
    "methodological, or technical angle; and "
    "(3) a canonical work or author lookup, such as a seminal title with its author in the "
    "original spelling, or a synonym with a review or handbook angle when no such work is known. "
    "Return mandatory_anchors as 1 to 3 short topic names, the English name first in the form "
    "of its encyclopedia article title, then the prompt-language name when it differs; a "
    "relevant source must mention at least one of them, so never list generic words. "
    "Return canonical_works as the seminal books, papers, standards, or websites with title, "
    "authors, work_kind, and a short rationale; list only works you are certain exist and "
    "return an empty list otherwise. "
    "Return key_entities_and_hubs as the main authors, organizations, and reference sites. "
    "Return disambiguation_exclusions as unrelated meanings that share words with the topic, "
    "for example biological tissue for a topic about organizational design. "
    "Return domain_profile as exactly one of stem_biomed (medicine and life sciences), "
    "stem_cs_physics (computing, mathematics, physics, engineering), "
    "social_governance_business (society, governance, law, economics, management), "
    "humanities (history, philosophy, arts, languages, religion), or "
    "general (mixed or uncertain; use it whenever two profiles apply)."
)
REPAIR_SYSTEM_PROMPT: str = (
    "You are repairing invalid or missing multilingual search query sets. "
    "For every requested language code, return a QuerySetDraft with exactly 3 distinct "
    "non-empty academic_queries, 3 book_queries, and 3 web_queries written natively in "
    "that language's required writing system. "
    "Never mix writing systems inside one word: write a Latin-script name as a separate word. "
    "When a verified native term is given, use it as the name of the topic."
)
NO_NATIVE_LABELS: Mapping[LanguageCode, str] = MappingProxyType({})


def _script_requirement_label(language: LanguageCode) -> str:
    if language == JAPANESE_CODE:
        return "kana or han"
    return LANGUAGE_SCRIPT[language]


def _repair_line(language: LanguageCode, reason: str, native_label: str | None) -> str:
    requirement = f"required script: {_script_requirement_label(language)}; reason: {reason}"
    if native_label is None:
        return f"- {language} ({requirement})"
    return f"- {language} ({requirement}; verified native term: {native_label})"


def build_brief_request(
    prompt_text: str,
    candidate_languages: tuple[LanguageCode, ...],
    keep_count: int,
    always_kept: tuple[LanguageCode, ...],
) -> CompletionRequest:
    candidates_csv = ", ".join(candidate_languages)
    always_kept_csv = ", ".join(always_kept)
    user_prompt = (
        f"<research_prompt>{prompt_text}</research_prompt>\n"
        f"candidate_languages: {candidates_csv}\n"
        f"keep_count: {keep_count}\n"
        f"always_kept: {always_kept_csv}"
    )
    return CompletionRequest(
        system_prompt=BRIEF_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        temperature=0.0,
    )


def build_repair_request(
    prompt_text: str,
    canonical_title: str,
    failed_languages: tuple[tuple[LanguageCode, str], ...],
    native_labels: Mapping[LanguageCode, str] = NO_NATIVE_LABELS,
) -> CompletionRequest:
    lines = [
        _repair_line(lang, reason, native_labels.get(lang)) for lang, reason in failed_languages
    ]
    user_prompt = (
        f"<research_prompt>{prompt_text}</research_prompt>\n"
        f"canonical_title: {canonical_title}\n"
        "Repair these languages:\n" + "\n".join(lines)
    )
    return CompletionRequest(
        system_prompt=REPAIR_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        temperature=0.0,
    )
