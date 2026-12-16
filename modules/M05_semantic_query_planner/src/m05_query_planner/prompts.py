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
    "Across the 3 queries in each category, cover complementary angles: "
    "(1) the core exact topic paired with its formal scientific or domain term, "
    "(2) an applied, methodological, or technical angle, and "
    "(3) a broader synonym or review/handbook angle."
)
REPAIR_SYSTEM_PROMPT: str = (
    "You are repairing invalid or missing multilingual search query sets. "
    "For every requested language code, return a QuerySetDraft with exactly 3 distinct "
    "non-empty academic_queries, 3 book_queries, and 3 web_queries written natively in "
    "that language's required writing system."
)


def _script_requirement_label(language: LanguageCode) -> str:
    if language == JAPANESE_CODE:
        return "kana or han"
    return LANGUAGE_SCRIPT[language]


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
) -> CompletionRequest:
    lines = [
        f"- {lang} (required script: {_script_requirement_label(lang)}; reason: {reason})"
        for lang, reason in failed_languages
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
