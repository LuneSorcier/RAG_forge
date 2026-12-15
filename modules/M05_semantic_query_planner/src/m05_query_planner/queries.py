import hashlib
import json
import unicodedata
from dataclasses import dataclass

from m02_runtime.api import char_script, dominant_script
from m02_runtime.contracts import (
    DEPTH_BUDGETS,
    LANGUAGE_SCRIPT,
    UNSPACED_SCRIPTS,
    DepthProfileName,
    LanguageCode,
    ScriptName,
)
from m05_query_planner.contracts import (
    LocalizedQuerySet,
    PlanningMode,
    QuerySetDraft,
    SemanticResearchBrief,
)
from m05_query_planner.languages import (
    ENGLISH_CODE,
    FALLBACK_STOPWORDS,
    detect_prompt_language,
    expected_scripts_for,
)

QUERIES_PER_CATEGORY: int = 3
MIN_THEME_LETTERS: int = 3
MIN_MULTIWORD_TOKENS: int = 2
MAX_FALLBACK_THEMES: int = 5
DEFAULT_SUBJECT_DOMAIN: str = "general"
LATIN_SCRIPT: ScriptName = "latin"
ENGLISH_ACADEMIC_SUFFIXES: tuple[str, ...] = ("", " survey", " review")
ENGLISH_BOOK_SUFFIXES: tuple[str, ...] = ("", " handbook", " introduction")
ENGLISH_WEB_SUFFIXES: tuple[str, ...] = ("", " tutorial", " discussion")
COMBINING_MARK_CATEGORIES: frozenset[str] = frozenset({"Mn", "Mc"})


@dataclass(frozen=True)
class QuerySetValidation:
    query_set: LocalizedQuerySet | None
    failure_reason: str | None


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


def dedupe_clean_strings(items: tuple[str, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in items:
        stripped = item.strip()
        if not stripped:
            continue
        key = stripped.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(stripped)
    return tuple(cleaned)


def _has_required_script(language: LanguageCode, queries: tuple[str, ...]) -> bool:
    if LANGUAGE_SCRIPT[language] == LATIN_SCRIPT:
        return True
    required_scripts = expected_scripts_for(language)
    return any(char_script(char) in required_scripts for query in queries for char in query)


def validate_query_set(language: LanguageCode, draft: QuerySetDraft | None) -> QuerySetValidation:
    if draft is None:
        return QuerySetValidation(query_set=None, failure_reason="missing_query_set")
    academic = dedupe_clean_strings(draft.academic_queries)
    book = dedupe_clean_strings(draft.book_queries)
    web = dedupe_clean_strings(draft.web_queries)
    if min(len(academic), len(book), len(web)) < QUERIES_PER_CATEGORY:
        return QuerySetValidation(
            query_set=None,
            failure_reason="fewer_than_three_distinct_queries",
        )
    kept_academic = academic[:QUERIES_PER_CATEGORY]
    kept_book = book[:QUERIES_PER_CATEGORY]
    kept_web = web[:QUERIES_PER_CATEGORY]
    if not _has_required_script(language, kept_academic + kept_book + kept_web):
        return QuerySetValidation(query_set=None, failure_reason="missing_native_script")
    return QuerySetValidation(
        query_set=LocalizedQuerySet(
            language=language,
            academic_queries=kept_academic,
            book_queries=kept_book,
            web_queries=kept_web,
        ),
        failure_reason=None,
    )


def _is_word_char(char: str) -> bool:
    category = unicodedata.category(char)
    return category.startswith("L") or category in COMBINING_MARK_CATEGORIES


def _letter_count(word: str) -> int:
    return sum(1 for char in word if unicodedata.category(char).startswith("L"))


def _flush_phrase(phrase_words: list[str], phrases: list[str]) -> None:
    if phrase_words:
        phrases.append(" ".join(phrase_words))
        phrase_words.clear()


def _consume_token(current: list[str], phrase_words: list[str], phrases: list[str]) -> None:
    if not current:
        return
    word = "".join(current)
    current.clear()
    if word.casefold() in FALLBACK_STOPWORDS or _letter_count(word) < MIN_THEME_LETTERS:
        _flush_phrase(phrase_words, phrases)
        return
    phrase_words.append(word)


def extract_fallback_themes(prompt_text: str) -> tuple[str, ...]:
    if dominant_script(prompt_text) in UNSPACED_SCRIPTS:
        return (prompt_text,)
    phrases: list[str] = []
    phrase_words: list[str] = []
    current: list[str] = []
    for char in prompt_text:
        if _is_word_char(char):
            current.append(char)
            continue
        _consume_token(current, phrase_words, phrases)
        if not char.isspace() and char != "-":
            _flush_phrase(phrase_words, phrases)
    _consume_token(current, phrase_words, phrases)
    _flush_phrase(phrase_words, phrases)
    return dedupe_clean_strings(tuple(phrases))[:MAX_FALLBACK_THEMES]


def _core_subject_phrase(prompt_text: str) -> str | None:
    phrases = extract_fallback_themes(prompt_text)
    multi_word = [phrase for phrase in phrases if " " in phrase]
    if multi_word:
        return max(multi_word, key=lambda phrase: (len(phrase.split()), len(phrase)))
    if len(prompt_text.split()) >= MIN_MULTIWORD_TOKENS:
        cleaned = prompt_text.replace('"', "").strip()
        return cleaned if cleaned else None
    return None


def _quote_phrase_in_prompt(prompt_text: str, phrase: str) -> str:
    quoted = f'"{phrase}"'
    if quoted in prompt_text:
        return prompt_text
    if phrase in prompt_text:
        return prompt_text.replace(phrase, quoted, 1)
    return quoted


def _english_fallback_query_set(prompt_text: str) -> LocalizedQuerySet:
    core_phrase = _core_subject_phrase(prompt_text)
    if core_phrase is None:
        return LocalizedQuerySet(
            language=ENGLISH_CODE,
            academic_queries=tuple(
                f"{prompt_text}{suffix}" for suffix in ENGLISH_ACADEMIC_SUFFIXES
            ),
            book_queries=tuple(f"{prompt_text}{suffix}" for suffix in ENGLISH_BOOK_SUFFIXES),
            web_queries=tuple(f"{prompt_text}{suffix}" for suffix in ENGLISH_WEB_SUFFIXES),
        )
    quoted_prompt = _quote_phrase_in_prompt(prompt_text, core_phrase)
    quoted_core = f'"{core_phrase}"'
    academic = dedupe_clean_strings(
        (quoted_prompt, f"{quoted_core} survey", f"{prompt_text} review", f"{quoted_core} review")
    )[:QUERIES_PER_CATEGORY]
    books = tuple(f"{prompt_text}{suffix}" for suffix in ENGLISH_BOOK_SUFFIXES)
    web = dedupe_clean_strings(
        (
            quoted_prompt,
            f"{prompt_text} tutorial",
            f"{prompt_text} discussion",
            f"{quoted_core} tutorial",
        )
    )[:QUERIES_PER_CATEGORY]
    return LocalizedQuerySet(
        language=ENGLISH_CODE,
        academic_queries=academic,
        book_queries=books,
        web_queries=web,
    )


def build_fallback_query_set(language: LanguageCode, prompt_text: str) -> LocalizedQuerySet:
    if language == ENGLISH_CODE:
        return _english_fallback_query_set(prompt_text)
    return LocalizedQuerySet(
        language=language,
        academic_queries=(prompt_text,),
        book_queries=(prompt_text,),
        web_queries=(prompt_text,),
    )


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
