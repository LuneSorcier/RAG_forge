import unicodedata
from dataclasses import dataclass

from m02_runtime.api import char_script, dominant_script
from m02_runtime.contracts import (
    LANGUAGE_SCRIPT,
    UNSPACED_SCRIPTS,
    LanguageCode,
    ScriptName,
)
from m05_query_planner.contracts import LocalizedQuerySet, QuerySetDraft
from m05_query_planner.languages import (
    ENGLISH_CODE,
    FALLBACK_STOPWORDS,
    expected_scripts_for,
)
from m05_query_planner.script_purity import script_purity_failure

QUERIES_PER_CATEGORY: int = 3
MIN_THEME_LETTERS: int = 3
MIN_MULTIWORD_TOKENS: int = 2
MAX_FALLBACK_THEMES: int = 5
LATIN_SCRIPT: ScriptName = "latin"
ENGLISH_ACADEMIC_SUFFIXES: tuple[str, ...] = ("", " survey", " review")
ENGLISH_BOOK_SUFFIXES: tuple[str, ...] = ("", " handbook", " introduction")
ENGLISH_WEB_SUFFIXES: tuple[str, ...] = ("", " tutorial", " discussion")
COMBINING_MARK_CATEGORIES: frozenset[str] = frozenset({"Mn", "Mc"})


@dataclass(frozen=True)
class QuerySetValidation:
    query_set: LocalizedQuerySet | None
    failure_reason: str | None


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


def _script_failure(language: LanguageCode, queries: tuple[str, ...]) -> str | None:
    if not _has_required_script(language, queries):
        return "missing_native_script"
    return script_purity_failure(language, queries)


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
    script_failure = _script_failure(language, kept_academic + kept_book + kept_web)
    if script_failure is not None:
        return QuerySetValidation(query_set=None, failure_reason=script_failure)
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
