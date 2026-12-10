import math
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal

from pydantic import BaseModel, Field

from m10_acquisition_planner.contracts import PlannedSourceItem, SourceRole
from m10_acquisition_planner.scoring import CosineScored, LlmVerdict

EMBEDDING_ONLY_RATIONALE: str = "Ranked by text similarity only because the AI was unavailable"


class RankedSource(BaseModel, frozen=True, extra="forbid"):
    scored: CosineScored = Field(description="Source with its cosine score")
    llm_score: float | None = Field(description="LLM score or None")
    semantic_score: float = Field(description="Combined score")
    rationale: str = Field(description="Relevance rationale")


def combine_scores(
    shortlist: Sequence[CosineScored],
    verdicts: Sequence[LlmVerdict] | None,
) -> tuple[RankedSource, ...]:
    if verdicts is None:
        return tuple(
            RankedSource(
                scored=item,
                llm_score=None,
                semantic_score=item.cosine_score,
                rationale=EMBEDDING_ONLY_RATIONALE,
            )
            for item in shortlist
        )
    return tuple(
        RankedSource(
            scored=item,
            llm_score=verdict.score,
            semantic_score=0.5 * item.cosine_score + 0.5 * verdict.score,
            rationale=verdict.rationale,
        )
        for item, verdict in zip(shortlist, verdicts, strict=True)
    )


def rank_sources(ranked: Sequence[RankedSource], min_score: float) -> tuple[RankedSource, ...]:
    kept = [item for item in ranked if item.semantic_score >= min_score]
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
