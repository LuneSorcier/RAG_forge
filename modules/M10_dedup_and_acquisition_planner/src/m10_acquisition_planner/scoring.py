import math
from collections.abc import Sequence

from pydantic import BaseModel, Field

from m02_runtime.api import RuntimeContext
from m03_llm_gateway.contracts import LlmGateway, LlmInvalidOutput, LlmUnavailable
from m04_embeddings.contracts import EmbeddingEngine
from m10_acquisition_planner.contracts import MODULE_ID, CandidateScore, ScoreBatch
from m10_acquisition_planner.merging import MergedSource
from m10_acquisition_planner.prompts import build_score_request

MISSING_SCORE_RATIONALE: str = "The AI returned no score for this source"


class CosineScored(BaseModel, frozen=True, extra="forbid"):
    source: MergedSource = Field(description="Deduplicated source")
    cosine_score: float = Field(description="Embedding relevance between 0 and 1")


class LlmVerdict(BaseModel, frozen=True, extra="forbid"):
    score: float = Field(description="Clamped LLM score between 0 and 1")
    rationale: str = Field(description="LLM rationale")


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    norms = math.sqrt(sum(value * value for value in left)) * math.sqrt(
        sum(value * value for value in right)
    )
    if norms == 0.0:
        return 0.0
    return sum(first * second for first, second in zip(left, right, strict=True)) / norms


def shortlist_by_cosine(
    engine: EmbeddingEngine,
    query_text: str,
    sources: Sequence[MergedSource],
    shortlist_size: int,
) -> tuple[CosineScored, ...]:
    if not sources:
        return ()
    query_vector = engine.embed((query_text,), "query").vectors[0]
    passages = engine.embed(tuple(f"{item.title}\n{item.snippet}" for item in sources), "passage")
    cosines = [_cosine(query_vector, vector) for vector in passages.vectors]
    order = sorted(
        range(len(sources)),
        key=lambda index: (-cosines[index], sources[index].priority_rank, index),
    )
    return tuple(
        CosineScored(
            source=sources[index],
            cosine_score=_clamp(engine.relevance(cosines[index])),
        )
        for index in order[:shortlist_size]
    )


def _clamp(value: float) -> float:
    if math.isnan(value):
        return 0.0
    return min(1.0, max(0.0, value))


def _verdicts_for_batch(scores: Sequence[CandidateScore], size: int) -> tuple[LlmVerdict, ...]:
    by_number: dict[int, CandidateScore] = {}
    for entry in scores:
        by_number.setdefault(entry.number, entry)
    missing = LlmVerdict(score=0.0, rationale=MISSING_SCORE_RATIONALE)
    return tuple(
        LlmVerdict(score=_clamp(found.score), rationale=found.rationale.strip())
        if (found := by_number.get(number)) is not None
        else missing
        for number in range(1, size + 1)
    )


def score_with_llm(
    context: RuntimeContext,
    llm: LlmGateway,
    topic: tuple[str, tuple[str, ...]],
    shortlist: Sequence[CosineScored],
    batch_size: int,
) -> tuple[LlmVerdict, ...] | None:
    verdicts: list[LlmVerdict] = []
    for start in range(0, len(shortlist), batch_size):
        context.cancel.raise_if_cancelled()
        batch = [item.source for item in shortlist[start : start + batch_size]]
        request = build_score_request(topic[0], topic[1], batch)
        try:
            result = llm.complete(request, ScoreBatch)
        except (LlmUnavailable, LlmInvalidOutput) as error:
            context.logger.event(
                MODULE_ID,
                "WARNING",
                "llm_ranking_unavailable",
                {"error": type(error).__name__, "batch_start": start},
            )
            return None
        verdicts.extend(_verdicts_for_batch(result.value.scores, len(batch)))
    return tuple(verdicts)
