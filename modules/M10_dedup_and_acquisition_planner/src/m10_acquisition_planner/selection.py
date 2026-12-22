import math
import re
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal

from pydantic import BaseModel, Field

from m10_acquisition_planner.contracts import PlannedSourceItem, SourceRole
from m10_acquisition_planner.scoring import CosineScored, LlmVerdict

EMBEDDING_ONLY_RATIONALE: str = "Ranked by text similarity only because the AI was unavailable"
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
MIN_PLURAL_STEM_LENGTH: int = 5
MIN_MULTI_TOKEN_MATCH: int = 2
LEXICAL_ANCHOR_PENALTY_FACTOR: float = 0.45
WORD_TOKEN_PATTERN: re.Pattern[str] = re.compile(r"[^\W_]+")
SEGMENT_SPLIT_PATTERN: re.Pattern[str] = re.compile(r"[,:;()\[\]?!.]+")


class RankedSource(BaseModel, frozen=True, extra="forbid"):
    scored: CosineScored = Field(description="Source with its cosine score")
    llm_score: float | None = Field(description="LLM score or None")
    semantic_score: float = Field(description="Combined score")
    rationale: str = Field(description="Relevance rationale")


def _has_latin_letters(text: str) -> bool:
    return any(char.isascii() and char.isalpha() for char in text)


def _stem_token(token: str) -> str:
    if len(token) < MIN_PLURAL_STEM_LENGTH:
        return token
    if token.endswith("ies"):
        return token[:-3] + "y"
    if token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _segment_phrases_and_tokens(segment: str) -> tuple[list[tuple[str, ...]], set[str]]:
    phrases: list[tuple[str, ...]] = []
    tokens: set[str] = set()
    run: list[str] = []
    for raw_word in WORD_TOKEN_PATTERN.findall(segment.casefold()):
        if len(raw_word) < MIN_ANCHOR_TOKEN_LENGTH or raw_word in ANCHOR_STOPWORDS:
            if len(run) >= MIN_MULTI_TOKEN_MATCH:
                phrases.append(tuple(run))
            run = []
            continue
        stemmed = _stem_token(raw_word)
        tokens.add(stemmed)
        run.append(stemmed)
    if len(run) >= MIN_MULTI_TOKEN_MATCH:
        phrases.append(tuple(run))
    return phrases, tokens


def _extract_anchors(
    anchor_texts: Sequence[str],
) -> tuple[tuple[tuple[str, ...], ...], frozenset[str], bool]:
    phrases: list[tuple[str, ...]] = []
    tokens: set[str] = set()
    for text in anchor_texts:
        for segment in SEGMENT_SPLIT_PATTERN.split(text):
            seg_phrases, seg_tokens = _segment_phrases_and_tokens(segment)
            phrases.extend(seg_phrases)
            tokens.update(seg_tokens)
    unique_phrases = tuple(dict.fromkeys(phrases))
    anchor_is_latin = any(_has_latin_letters(text) for text in anchor_texts)
    return unique_phrases, frozenset(tokens), anchor_is_latin


def _passes_lexical_anchor(
    candidate_text: str,
    phrases: tuple[tuple[str, ...], ...],
    anchor_tokens: frozenset[str],
    *,
    anchor_is_latin: bool,
) -> bool:
    if not anchor_tokens or anchor_is_latin != _has_latin_letters(candidate_text):
        return True
    candidate_tokens = {
        _stem_token(word)
        for word in WORD_TOKEN_PATTERN.findall(candidate_text.casefold())
        if len(word) >= MIN_ANCHOR_TOKEN_LENGTH
    }
    if phrases:
        return any(all(word in candidate_tokens for word in phrase) for phrase in phrases)
    if len(anchor_tokens) >= MIN_MULTI_TOKEN_MATCH:
        return len(anchor_tokens & candidate_tokens) >= MIN_MULTI_TOKEN_MATCH
    return bool(anchor_tokens & candidate_tokens)


def _embedding_only_score(
    item: CosineScored,
    phrases: tuple[tuple[str, ...], ...],
    anchor_tokens: frozenset[str],
    *,
    anchor_is_latin: bool,
) -> float:
    candidate_text = f"{item.source.title}\n{item.source.snippet}"
    if _passes_lexical_anchor(
        candidate_text, phrases, anchor_tokens, anchor_is_latin=anchor_is_latin
    ):
        return item.cosine_score
    return item.cosine_score * LEXICAL_ANCHOR_PENALTY_FACTOR


def _ranked_for_item(
    item: CosineScored,
    verdict: LlmVerdict | None,
    anchors: tuple[tuple[tuple[str, ...], ...], frozenset[str], bool],
) -> RankedSource:
    if verdict is None:
        phrases, anchor_tokens, anchor_is_latin = anchors
        return RankedSource(
            scored=item,
            llm_score=None,
            semantic_score=_embedding_only_score(
                item, phrases, anchor_tokens, anchor_is_latin=anchor_is_latin
            ),
            rationale=EMBEDDING_ONLY_RATIONALE,
        )
    return RankedSource(
        scored=item,
        llm_score=verdict.score,
        semantic_score=0.5 * item.cosine_score + 0.5 * verdict.score,
        rationale=verdict.rationale,
    )


def combine_scores(
    shortlist: Sequence[CosineScored],
    verdicts: Sequence[LlmVerdict | None] | None,
    *,
    anchor_texts: Sequence[str] = (),
) -> tuple[RankedSource, ...]:
    anchors = _extract_anchors(anchor_texts)
    if verdicts is None:
        return tuple(_ranked_for_item(item, None, anchors) for item in shortlist)
    return tuple(
        _ranked_for_item(item, verdict, anchors)
        for item, verdict in zip(shortlist, verdicts, strict=True)
    )


def rank_sources(
    ranked: Sequence[RankedSource],
    min_score: float,
    *,
    fallback_min_score: float | None = None,
) -> tuple[RankedSource, ...]:
    unscored_floor = min_score if fallback_min_score is None else fallback_min_score
    kept = [
        item
        for item in ranked
        if item.semantic_score >= (unscored_floor if item.llm_score is None else min_score)
    ]
    return tuple(
        sorted(
            kept,
            key=lambda item: (
                -item.semantic_score,
                item.scored.source.priority_rank,
                item.scored.source.canonical_id,
            ),
        )
    )


def _next_primary(remaining: list[RankedSource], counts: Counter[str], cap: int) -> int:
    for index, item in enumerate(remaining):
        language = item.scored.source.language
        if language is None or counts[language] < cap:
            return index
    return 0


def choose_slots(
    ranked: Sequence[RankedSource],
    source_budget: int,
    reserve_budget: int,
    max_language_share: float,
) -> tuple[tuple[RankedSource, SourceRole], ...]:
    cap = math.ceil(Decimal(str(max_language_share)) * source_budget)
    remaining = list(ranked)
    counts: Counter[str] = Counter()
    primaries: list[RankedSource] = []
    while remaining and len(primaries) < source_budget:
        chosen = remaining.pop(_next_primary(remaining, counts, cap))
        if chosen.scored.source.language is not None:
            counts[chosen.scored.source.language] += 1
        primaries.append(chosen)
    reserves = remaining[:reserve_budget]
    primary_role: SourceRole = "primary"
    reserve_role: SourceRole = "reserve"
    primary_slots = tuple((item, primary_role) for item in primaries)
    reserve_slots = tuple((item, reserve_role) for item in reserves)
    return primary_slots + reserve_slots


def to_planned_item(rank: int, item: RankedSource, role: SourceRole) -> PlannedSourceItem:
    source = item.scored.source
    return PlannedSourceItem(
        canonical_id=source.canonical_id,
        rank=rank,
        role=role,
        included=True,
        source_kind=source.source_kind,
        title=source.title,
        authors=source.authors,
        publication_year=source.publication_year,
        doi=source.doi,
        isbn=source.isbn,
        arxiv_id=source.arxiv_id,
        license_label=source.license_label,
        download_links=source.download_links,
        discovered_by_providers=source.providers,
        language=source.language,
        language_from_record=source.language_from_record,
        cosine_score=item.scored.cosine_score,
        llm_score=item.llm_score,
        semantic_score=item.semantic_score,
        relevance_rationale=item.rationale,
    )
