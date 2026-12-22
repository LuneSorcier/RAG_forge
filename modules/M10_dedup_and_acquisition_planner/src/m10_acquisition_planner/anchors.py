import re
import unicodedata
from collections.abc import Mapping, Sequence

from pydantic import BaseModel, Field

from m02_runtime.contracts import LanguageCode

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
MIN_MULTI_TOKEN_MATCH: int = 2
WORD_TOKEN_PATTERN: re.Pattern[str] = re.compile(r"[^\W_]+")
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


def _is_latin_word(word: str) -> bool:
    return all(
        not char.isalpha() or unicodedata.name(char, "").startswith("LATIN") for char in word
    )


def _is_significant(word: str) -> bool:
    if word in ANCHOR_STOPWORDS:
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


def _single_term_anchor(words: Sequence[str]) -> tuple[str, ...] | None:
    significant = [word for word in words if _is_significant(word)]
    if len(significant) == 1 and len(significant[0]) >= MIN_SINGLE_ANCHOR_LENGTH:
        return (_stem_token(significant[0]),)
    return None


def _segment_anchors(segment: str) -> tuple[list[tuple[str, ...]], set[str]]:
    words = WORD_TOKEN_PATTERN.findall(segment.casefold())
    phrases: list[tuple[str, ...]] = []
    tokens: set[str] = set()
    run: list[str] = []
    for raw_word in [*words, ""]:
        if _is_significant(raw_word):
            stemmed = _stem_token(raw_word)
            tokens.add(stemmed)
            run.append(stemmed)
            continue
        if len(run) >= MIN_MULTI_TOKEN_MATCH:
            phrases.append(tuple(run))
        run = []
    single_term = _single_term_anchor(words)
    if single_term is not None:
        phrases.append(single_term)
    return phrases, tokens


def extract_anchors(anchor_texts: Sequence[str]) -> AnchorSet:
    phrases: list[tuple[str, ...]] = []
    tokens: set[str] = set()
    for text in anchor_texts:
        for segment in SEGMENT_SPLIT_PATTERN.split(text):
            segment_phrases, segment_tokens = _segment_anchors(segment)
            phrases.extend(segment_phrases)
            tokens.update(segment_tokens)
    return AnchorSet(phrases=tuple(dict.fromkeys(phrases)), tokens=frozenset(tokens))


def _merge_anchor_sets(first: AnchorSet, second: AnchorSet) -> AnchorSet:
    return AnchorSet(
        phrases=tuple(dict.fromkeys((*first.phrases, *second.phrases))),
        tokens=first.tokens | second.tokens,
    )


def build_anchor_index(
    core_texts: Sequence[str],
    localized_texts: Mapping[LanguageCode, str],
    prompt_language: LanguageCode | None,
) -> LexicalAnchorIndex:
    core = extract_anchors(core_texts)
    localized = {
        language: _merge_anchor_sets(core, extract_anchors((text,)))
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
    folded_text = candidate_text.casefold()
    candidate_tokens = frozenset(
        _stem_token(word)
        for word in WORD_TOKEN_PATTERN.findall(folded_text)
        if _is_significant(word)
    )
    if anchors.phrases:
        return any(
            all(_word_present(word, candidate_tokens, folded_text) for word in phrase)
            for phrase in anchors.phrases
        )
    matched = sum(
        1 for token in anchors.tokens if _word_present(token, candidate_tokens, folded_text)
    )
    needed = MIN_MULTI_TOKEN_MATCH if len(anchors.tokens) >= MIN_MULTI_TOKEN_MATCH else 1
    return matched >= needed
