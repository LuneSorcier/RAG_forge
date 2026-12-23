import re
from collections.abc import Iterable
from itertools import chain, zip_longest

from m06_harvest_core.contracts import LanguageQueries

MAX_CONCEPT_WORDS: int = 4
MAX_TERMS_PER_LANGUAGE: int = 5
QUOTED_PHRASE_PATTERN: re.Pattern[str] = re.compile(
    r'["\u201c\u201d\u201e\u00ab\u00bb]([^"\u201c\u201d\u201e\u00ab\u00bb]+)'
    r'["\u201c\u201d\u201e\u00ab\u00bb]'
)
CLAUSE_BREAK_PATTERN: re.Pattern[str] = re.compile(
    r'[:;,()\[\]{}|!?"\u2013\u2014\u2026\u201c\u201d\u201e\u00ab\u00bb'
    r"\u3001\u3002\u300c\u300d\uff01\uff08\uff09\uff0c\uff1a\uff1b\uff1f\u060c\u061b\u061f\u0964]"
    r"|\s-\s"
)
LEADING_GENRE_PATTERN: re.Pattern[str] = re.compile(
    r"^(?:the\s+|an?\s+)?(?:(?:systematic|literature|empirical|critical|case)\s+)*"
    r"(?:reviews?|surveys?|stud(?:y|ies)|overview|introduction|analysis|evaluation|assessment"
    r"|impacts?|effects?|effectiveness|role|implementation|applications?)"
    r"\s+(?:of|on|to|for)\s+(?:the\s+)?",
    re.IGNORECASE,
)
TRAILING_GENRE_PATTERN: re.Pattern[str] = re.compile(
    r"\s+(?:(?:(?:systematic|literature)\s+)*(?:reviews?|surveys?)"
    r"|(?:(?:empirical|case)\s+)+stud(?:y|ies)"
    r"|overview|handbook|introduction|tutorial|guide|discussion|benchmark)$",
    re.IGNORECASE,
)
CONNECTOR_PATTERN: re.Pattern[str] = re.compile(
    r"and|as|at|by|for|from|in|into|of|on|or|the|through|to|under|versus|vs\.?|within|with"
    r"|e|em|no|na|nos|nas|para|por|com|de|da|do|das|dos|como|sobre"
    r"|y|en|el|la|los|las|con|del|et|dans|pour|par|sur|avec|des|du|les|aux?"
    r"|di|della|nel|nella|per|und|im|f\u00fcr|mit|von|der|die|das|zur|zum"
    r"|van|voor|met|het|een|op",
    re.IGNORECASE,
)


def _shortened(phrase: str) -> str:
    words = phrase.split()
    if len(words) <= MAX_CONCEPT_WORDS:
        return " ".join(words)
    connector_positions = [
        position
        for position in range(1, MAX_CONCEPT_WORDS + 1)
        if CONNECTOR_PATTERN.fullmatch(words[position])
    ]
    end = connector_positions[-1] if connector_positions else MAX_CONCEPT_WORDS
    while end > 1 and CONNECTOR_PATTERN.fullmatch(words[end - 1]):
        end -= 1
    return " ".join(words[:end])


def _without_genre_words(clause: str) -> str:
    collapsed = " ".join(clause.split())
    return TRAILING_GENRE_PATTERN.sub("", LEADING_GENRE_PATTERN.sub("", collapsed))


def _has_word(phrase: str) -> bool:
    return any(character.isalnum() for character in phrase)


def _concept_phrases(raw_query: str) -> tuple[str, ...]:
    quoted = [phrase for phrase in QUOTED_PHRASE_PATTERN.findall(raw_query) if _has_word(phrase)]
    clauses = quoted or [_without_genre_words(c) for c in CLAUSE_BREAK_PATTERN.split(raw_query)]
    return tuple(_shortened(clause) for clause in clauses if _has_word(clause))


def _deduplicated(phrases: Iterable[str]) -> tuple[str, ...]:
    unique: dict[str, str] = {}
    for phrase in phrases:
        unique.setdefault(phrase.casefold(), phrase)
    return tuple(unique.values())


def wikipedia_concept_terms(group: LanguageQueries) -> tuple[str, ...]:
    has_academic = any(query.strip() for query in group.academic_queries)
    source_queries = group.academic_queries if has_academic else group.web_queries
    phrases_by_query = [_concept_phrases(query) for query in source_queries]
    interleaved = chain.from_iterable(zip_longest(*phrases_by_query, fillvalue=""))
    return _deduplicated(phrase for phrase in interleaved if phrase)[:MAX_TERMS_PER_LANGUAGE]
