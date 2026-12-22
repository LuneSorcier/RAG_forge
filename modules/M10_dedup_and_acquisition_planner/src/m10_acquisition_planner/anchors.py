import re
import unicodedata
from collections.abc import Mapping, Sequence

from pydantic import BaseModel, Field

from m02_runtime.contracts import LanguageCode
from m10_acquisition_planner.function_words import FOREIGN_FUNCTION_WORDS

ANCHOR_STOPWORDS: frozenset[str] = frozenset(
    {
        "about",
        "and",
        "are",
        "for",
        "from",
        "how",
        "into",
        "over",
        "that",
        "the",
        "this",
        "through",
        "under",
        "using",
        "what",
        "when",
        "where",
        "which",
        "why",
        "with",
    }
)
MIN_ANCHOR_TOKEN_LENGTH: int = 3
MIN_NON_LATIN_TOKEN_LENGTH: int = 2
MIN_SINGLE_ANCHOR_LENGTH: int = 4
MIN_PLURAL_STEM_LENGTH: int = 5
MAX_NON_LATIN_TERM_LENGTH: int = 16
MIN_MULTI_TOKEN_MATCH: int = 2
MIN_CONSENSUS_QUERY_LINES: int = 2
MIN_INFLECTED_LENGTH: int = 8
INFLECTION_SUFFIX_LENGTH: int = 2
SEGMENT_SPLIT_PATTERN: re.Pattern[str] = re.compile(
    r"[,:;()\[\]?!.\n\r\uff0c\u3002\uff1b\uff1a\uff1f\uff01\uff08\uff09\u3001]+"
)


class AnchorSet(BaseModel, frozen=True, extra="forbid"):
    phrases: tuple[tuple[str, ...], ...] = Field(
        description="Anchor phrases; a candidate passes when it contains every word of one"
    )
    tokens: frozenset[str] = Field(
        description="Significant anchor tokens, used for overlap matching when no phrase exists"
    )
    loose_groups: tuple[frozenset[str], ...] = Field(
        default=(),
        description="Long localized query terms; a candidate passes with any two from one group",
    )


class LexicalAnchorIndex(BaseModel, frozen=True, extra="forbid"):
    core: AnchorSet = Field(description="Anchors from the brief title and core themes")
    localized: dict[LanguageCode, AnchorSet] = Field(
        description="Per-language anchors merging localized query anchors with the core anchors"
    )
    prompt_language: LanguageCode | None = Field(
        description="Language of the core anchors, or None when unknown"
    )

    def anchors_for(self, language: LanguageCode | None) -> AnchorSet | None:
        if language is not None and language in self.localized:
            return self.localized[language]
        if language is None or self.prompt_language is None or language == self.prompt_language:
            return self.core
        return None


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text.casefold())


def _split_words(text: str) -> list[str]:
    return "".join(
        char if char.isalnum() or unicodedata.category(char).startswith("M") else " "
        for char in _fold(text)
    ).split()


def _is_latin_word(word: str) -> bool:
    return all(
        not char.isalpha() or unicodedata.name(char, "").startswith("LATIN") for char in word
    )


def _is_significant(word: str, extra_stopwords: frozenset[str] = frozenset()) -> bool:
    if word in ANCHOR_STOPWORDS or word in extra_stopwords:
        return False
    minimum = MIN_ANCHOR_TOKEN_LENGTH if _is_latin_word(word) else MIN_NON_LATIN_TOKEN_LENGTH
    return len(word) >= minimum


def _stem_token(token: str) -> str:
    if len(token) < MIN_PLURAL_STEM_LENGTH or not _is_latin_word(token):
        return token
    if token.endswith("ies"):
        return token[:-3] + "y"
    if token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _is_specific(word: str) -> bool:
    minimum = MIN_SINGLE_ANCHOR_LENGTH if _is_latin_word(word) else MIN_NON_LATIN_TOKEN_LENGTH
    return len(word) >= minimum


def _single_term_anchor(
    words: Sequence[str], extra_stopwords: frozenset[str] = frozenset()
) -> tuple[str, ...] | None:
    significant = [word for word in words if _is_significant(word, extra_stopwords)]
    if len(significant) == 1 and _is_specific(significant[0]):
        return (_stem_token(significant[0]),)
    return None


def _segment_anchors(
    segment: str, extra_stopwords: frozenset[str] = frozenset()
) -> tuple[list[tuple[str, ...]], set[str]]:
    words = _split_words(segment)
    phrases: list[tuple[str, ...]] = []
    tokens: set[str] = set()
    run: list[str] = []
    for raw_word in [*words, ""]:
        if _is_significant(raw_word, extra_stopwords):
            stemmed = _stem_token(raw_word)
            tokens.add(stemmed)
            run.append(stemmed)
            continue
        if len(run) >= MIN_MULTI_TOKEN_MATCH:
            phrases.append(tuple(run))
        run = []
    single_term = _single_term_anchor(words, extra_stopwords)
    if single_term is not None:
        phrases.append(single_term)
    return phrases, tokens


def extract_anchors(
    anchor_texts: Sequence[str], extra_stopwords: frozenset[str] = frozenset()
) -> AnchorSet:
    phrases: list[tuple[str, ...]] = []
    tokens: set[str] = set()
    for text in anchor_texts:
        for segment in SEGMENT_SPLIT_PATTERN.split(text):
            segment_phrases, segment_tokens = _segment_anchors(segment, extra_stopwords)
            phrases.extend(segment_phrases)
            tokens.update(segment_tokens)
    return AnchorSet(phrases=tuple(dict.fromkeys(phrases)), tokens=frozenset(tokens))


def _merge_anchor_sets(first: AnchorSet, second: AnchorSet) -> AnchorSet:
    return AnchorSet(
        phrases=tuple(dict.fromkeys((*first.phrases, *second.phrases))),
        tokens=first.tokens | second.tokens,
        loose_groups=tuple(dict.fromkeys((*first.loose_groups, *second.loose_groups))),
    )


def _is_content_word(word: str) -> bool:
    if not _is_significant(word, FOREIGN_FUNCTION_WORDS):
        return False
    has_letter_case = word.upper() != word
    return len(word) >= MIN_SINGLE_ANCHOR_LENGTH if has_letter_case else _is_specific(word)


def _content_tokens(text: str) -> frozenset[str]:
    return frozenset(_stem_token(word) for word in _split_words(text) if _is_content_word(word))


def _line_mentions(token: str, folded_line: str, line_tokens: frozenset[str]) -> bool:
    if _word_present(token, line_tokens, folded_line):
        return True
    if len(token) < MIN_INFLECTED_LENGTH:
        return False
    return any(word.startswith(token[:-INFLECTION_SUFFIX_LENGTH]) for word in line_tokens)


def _consensus_tokens(lines: Sequence[str]) -> tuple[str, ...]:
    line_tokens = [(_fold(line), _content_tokens(line)) for line in lines]
    counts = {
        token: sum(1 for folded, tokens in line_tokens if _line_mentions(token, folded, tokens))
        for token in sorted(frozenset[str]().union(*(tokens for _, tokens in line_tokens)))
    }
    highest = max(counts.values(), default=0)
    if highest < MIN_CONSENSUS_QUERY_LINES:
        return ()
    return tuple(token for token, count in counts.items() if count == highest)


def _shares_core_language(core: AnchorSet, lines: Sequence[str]) -> bool:
    if not core.tokens:
        return False
    shared = sum(
        1
        for line in lines
        if passes_lexical_anchor(line, core)
        or len(_content_tokens(line) & core.tokens) >= MIN_MULTI_TOKEN_MATCH
    )
    return shared * 2 >= len(lines)


def _has_single_term(anchors: AnchorSet) -> bool:
    return any(
        len(phrase) == 1
        and (_is_latin_word(phrase[0]) or len(phrase[0]) <= MAX_NON_LATIN_TERM_LENGTH)
        for phrase in anchors.phrases
    )


def _localized_anchors(core: AnchorSet, text: str) -> AnchorSet:
    lines = tuple(dict.fromkeys(line.strip() for line in text.splitlines() if line.strip()))
    if _shares_core_language(core, lines):
        return core
    localized_strict = extract_anchors((text,), extra_stopwords=FOREIGN_FUNCTION_WORDS)
    strict = _merge_anchor_sets(core, localized_strict)
    if _has_single_term(localized_strict) and not _has_single_term(core):
        return strict
    consensus = _consensus_tokens(lines)
    segments = (_content_tokens(segment) for segment in SEGMENT_SPLIT_PATTERN.split(text))
    relaxed = AnchorSet(
        phrases=tuple((token,) for token in consensus),
        tokens=frozenset(consensus),
        loose_groups=tuple(group for group in segments if len(group) > MIN_MULTI_TOKEN_MATCH),
    )
    return _merge_anchor_sets(strict, relaxed)


def build_anchor_index(
    core_texts: Sequence[str],
    localized_texts: Mapping[LanguageCode, str],
    prompt_language: LanguageCode | None,
) -> LexicalAnchorIndex:
    core = extract_anchors(core_texts)
    localized = {
        language: _localized_anchors(core, text)
        for language, text in localized_texts.items()
        if text.strip()
    }
    return LexicalAnchorIndex(core=core, localized=localized, prompt_language=prompt_language)


def _word_present(word: str, candidate_tokens: frozenset[str], folded_text: str) -> bool:
    if word in candidate_tokens:
        return True
    return not _is_latin_word(word) and word in folded_text


def passes_lexical_anchor(candidate_text: str, anchors: AnchorSet) -> bool:
    if not anchors.tokens:
        return True
    folded_text = _fold(candidate_text)
    candidate_tokens = frozenset(
        _stem_token(word) for word in _split_words(folded_text) if _is_significant(word)
    )
    present = frozenset(
        token for token in anchors.tokens if _word_present(token, candidate_tokens, folded_text)
    )
    if anchors.phrases or anchors.loose_groups:
        return any(present.issuperset(phrase) for phrase in anchors.phrases) or any(
            len(group & present) >= MIN_MULTI_TOKEN_MATCH for group in anchors.loose_groups
        )
    matched = len(present)
    needed = MIN_MULTI_TOKEN_MATCH if len(anchors.tokens) >= MIN_MULTI_TOKEN_MATCH else 1
    return matched >= needed
