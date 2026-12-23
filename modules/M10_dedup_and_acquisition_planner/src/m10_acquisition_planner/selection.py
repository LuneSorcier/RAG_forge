import math
from collections import Counter
from collections.abc import Mapping, Sequence
from decimal import Decimal
from types import MappingProxyType

from pydantic import BaseModel, Field

from m02_runtime.contracts import LanguageCode
from m10_acquisition_planner.anchors import (
    AnchorSet,
    LexicalAnchorIndex,
    build_anchor_index,
    passes_lexical_anchor,
)
from m10_acquisition_planner.contracts import PlannedSourceItem, SourceRole
from m10_acquisition_planner.scoring import CosineScored, LlmVerdict

EMBEDDING_ONLY_RATIONALE: str = "Ranked by text similarity only because the AI was unavailable"
LEXICAL_ANCHOR_PENALTY_FACTOR: float = 0.45
EMPTY_LOCALIZED_ANCHORS: Mapping[LanguageCode, str] = MappingProxyType({})


class RankedSource(BaseModel, frozen=True, extra="forbid"):
    scored: CosineScored = Field(description="Source with its cosine score")
    llm_score: float | None = Field(description="LLM score or None")
    semantic_score: float = Field(description="Combined score")
    rationale: str = Field(description="Relevance rationale")
    lexical_anchor_penalized: bool = Field(
        default=False,
        description="True when the embedding-only score was cut by the lexical anchor penalty",
    )


def _embedding_only_ranked(item: CosineScored, anchors: AnchorSet | None) -> RankedSource:
    candidate_text = f"{item.source.title}\n{item.source.snippet}"
    penalized = anchors is not None and not passes_lexical_anchor(candidate_text, anchors)
    return RankedSource(
        scored=item,
        llm_score=None,
        semantic_score=item.cosine_score * LEXICAL_ANCHOR_PENALTY_FACTOR
        if penalized
        else item.cosine_score,
        rationale=EMBEDDING_ONLY_RATIONALE,
        lexical_anchor_penalized=penalized,
    )


def _ranked_for_item(
    item: CosineScored,
    verdict: LlmVerdict | None,
    index: LexicalAnchorIndex,
) -> RankedSource:
    if verdict is None:
        return _embedding_only_ranked(item, index.anchors_for(item.source.language))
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
    localized_anchor_texts: Mapping[LanguageCode, str] = EMPTY_LOCALIZED_ANCHORS,
    prompt_language: LanguageCode | None = None,
) -> tuple[RankedSource, ...]:
    index = build_anchor_index(anchor_texts, localized_anchor_texts, prompt_language)
    if verdicts is None:
        return tuple(_ranked_for_item(item, None, index) for item in shortlist)
    return tuple(
        _ranked_for_item(item, verdict, index)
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


def _fits_language_cap(item: RankedSource, counts: Counter[str], cap: int) -> bool:
    language = item.scored.source.language
    return language is None or counts[language] < cap


def _next_primary(remaining: list[tuple[int, RankedSource]], counts: Counter[str], cap: int) -> int:
    for index, (_, item) in enumerate(remaining):
        if _fits_language_cap(item, counts, cap):
            return index
    return 0


def _next_book_primary(
    remaining: list[tuple[int, RankedSource]], counts: Counter[str], cap: int
) -> int | None:
    for index, (_, item) in enumerate(remaining):
        if item.scored.source.source_kind == "book" and _fits_language_cap(item, counts, cap):
            return index
    return None


def _reserve_books(
    remaining: list[tuple[int, RankedSource]],
    counts: Counter[str],
    cap: int,
    quota: int,
) -> list[tuple[int, RankedSource]]:
    reserved: list[tuple[int, RankedSource]] = []
    while remaining and len(reserved) < quota:
        picked = _next_book_primary(remaining, counts, cap)
        if picked is None:
            break
        entry = remaining.pop(picked)
        if entry[1].scored.source.language is not None:
            counts[entry[1].scored.source.language] += 1
        reserved.append(entry)
    return reserved


def choose_slots(
    ranked: Sequence[RankedSource],
    source_budget: int,
    reserve_budget: int,
    max_language_share: float,
    min_book_share: float = 0.0,
) -> tuple[tuple[RankedSource, SourceRole], ...]:
    cap = math.ceil(Decimal(str(max_language_share)) * source_budget)
    book_quota = min(
        source_budget,
        max(0, math.ceil(Decimal(str(min_book_share)) * source_budget)),
    )
    remaining = list(enumerate(ranked))
    counts: Counter[str] = Counter()
    primaries = _reserve_books(remaining, counts, cap, book_quota)
    while remaining and len(primaries) < source_budget:
        entry = remaining.pop(_next_primary(remaining, counts, cap))
        if entry[1].scored.source.language is not None:
            counts[entry[1].scored.source.language] += 1
        primaries.append(entry)
    primaries.sort(key=lambda pair: pair[0])
    reserves = [item for _, item in remaining[:reserve_budget]]
    primary_role: SourceRole = "primary"
    reserve_role: SourceRole = "reserve"
    primary_slots = tuple((item, primary_role) for _, item in primaries)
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
