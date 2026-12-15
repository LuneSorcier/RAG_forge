from types import MappingProxyType

from m02_runtime.api import dominant_script
from m02_runtime.contracts import (
    LANGUAGE_SCRIPT,
    SUPPORTED_LANGUAGES,
    LanguageCode,
    ScriptName,
)

ENGLISH_CODE: LanguageCode = "en"
JAPANESE_CODE: LanguageCode = "ja"
LATIN_SCRIPT: ScriptName = "latin"
JAPANESE_SCRIPTS: frozenset[ScriptName] = frozenset({"kana", "han"})
FALLBACK_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "about",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "over",
        "that",
        "the",
        "their",
        "this",
        "to",
        "under",
        "using",
        "via",
        "what",
        "when",
        "where",
        "why",
        "with",
    }
)
LANGUAGE_CODE_MAP: MappingProxyType[str, LanguageCode] = MappingProxyType(
    {code: code for code in SUPPORTED_LANGUAGES}
)


def resolve_language_code(raw_code: str) -> LanguageCode | None:
    return LANGUAGE_CODE_MAP.get(raw_code.strip().lower())


def dedupe_language_codes(codes: tuple[LanguageCode, ...]) -> tuple[LanguageCode, ...]:
    seen: set[LanguageCode] = set()
    ordered: list[LanguageCode] = []
    for code in codes:
        if code not in seen:
            seen.add(code)
            ordered.append(code)
    return tuple(ordered)


def detect_prompt_language(prompt_text: str, default_language: LanguageCode) -> LanguageCode:
    script = dominant_script(prompt_text)
    if script is None or script == LATIN_SCRIPT:
        return default_language
    for code in SUPPORTED_LANGUAGES:
        if LANGUAGE_SCRIPT[code] == script:
            return code
    return default_language


def resolve_prompt_language(
    draft_language: str,
    prompt_text: str,
    default_language: LanguageCode,
) -> LanguageCode:
    resolved = resolve_language_code(draft_language)
    if resolved is not None:
        return resolved
    return detect_prompt_language(prompt_text, default_language)


def always_kept_languages(prompt_language: LanguageCode) -> tuple[LanguageCode, ...]:
    if prompt_language == ENGLISH_CODE:
        return (ENGLISH_CODE,)
    return (ENGLISH_CODE, prompt_language)


def select_search_languages(
    prompt_language: LanguageCode,
    setting_order: tuple[LanguageCode, ...],
    llm_order: tuple[str, ...],
    limit: int,
) -> tuple[LanguageCode, ...]:
    ordered: list[LanguageCode] = list(always_kept_languages(prompt_language))
    seen: set[LanguageCode] = set(ordered)
    candidate_set = frozenset(setting_order)
    for raw_code in llm_order:
        code = resolve_language_code(raw_code)
        if code is not None and code in candidate_set and code not in seen:
            seen.add(code)
            ordered.append(code)
    for code in setting_order:
        if code not in seen:
            seen.add(code)
            ordered.append(code)
    return tuple(ordered[:limit])


def expected_scripts_for(language: LanguageCode) -> frozenset[ScriptName]:
    if language == JAPANESE_CODE:
        return JAPANESE_SCRIPTS
    return frozenset({LANGUAGE_SCRIPT[language]})
