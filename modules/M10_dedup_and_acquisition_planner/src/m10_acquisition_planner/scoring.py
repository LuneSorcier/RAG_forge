import hashlib
import json
import math
from collections.abc import Mapping, Sequence

from pydantic import BaseModel, Field

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import LanguageCode
from m03_llm_gateway.contracts import (
    CompletionRequest,
    LlmGateway,
    LlmInvalidOutput,
    LlmUnavailable,
)
from m04_embeddings.contracts import EmbeddingEngine
from m10_acquisition_planner.contracts import MODULE_ID, CandidateScore, ScoreBatch
from m10_acquisition_planner.merging import MergedSource
from m10_acquisition_planner.prompts import build_score_request

MISSING_SCORE_RATIONALE: str = "The AI returned no score for this source"


class CosineScored(BaseModel, frozen=True, extra="forbid"):
    source: MergedSource = Field(description="Deduplicated source")
    cosine_score: float = Field(description="Embedding relevance between 0 and 1")


class ScoringTopic(BaseModel, frozen=True, extra="forbid"):
    canonical_title: str = Field(description="Research topic title shown to the LLM")
    core_themes: tuple[str, ...] = Field(description="Core themes shown to the LLM")
    inclusion_criteria: tuple[str, ...] = Field(
        default=(), description="Brief criteria a relevant source should meet"
    )
    exclusion_criteria: tuple[str, ...] = Field(
        default=(), description="Brief criteria that make a source irrelevant"
    )


type TopicInput = ScoringTopic | tuple[str, tuple[str, ...]]


def as_scoring_topic(topic: TopicInput) -> ScoringTopic:
    if isinstance(topic, ScoringTopic):
        return topic
    return ScoringTopic(canonical_title=topic[0], core_themes=topic[1])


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


def _needed_languages(
    sources: Sequence[MergedSource],
    localized_queries: Mapping[LanguageCode, str] | None,
) -> tuple[LanguageCode, ...]:
    if not localized_queries:
        return ()
    return tuple(
        dict.fromkeys(
            source.language
            for source in sources
            if source.language is not None and localized_queries.get(source.language, "").strip()
        )
    )


def _embed_queries(
    engine: EmbeddingEngine,
    query_text: str,
    sources: Sequence[MergedSource],
    localized_queries: Mapping[LanguageCode, str] | None,
) -> tuple[tuple[float, ...], dict[LanguageCode, tuple[float, ...]]]:
    needed = _needed_languages(sources, localized_queries)
    if not needed or not localized_queries:
        return engine.embed((query_text,), "query").vectors[0], {}
    query_texts = (query_text, *(localized_queries[lang] for lang in needed))
    vectors = engine.embed(query_texts, "query").vectors
    return vectors[0], dict(zip(needed, vectors[1:], strict=True))


def _best_cosine(
    default_vector: Sequence[float],
    localized_vectors: Mapping[LanguageCode, Sequence[float]],
    source: MergedSource,
    passage_vector: Sequence[float],
) -> float:
    default_score = _cosine(default_vector, passage_vector)
    localized_vector = (
        localized_vectors.get(source.language) if source.language is not None else None
    )
    if localized_vector is None:
        return default_score
    return max(default_score, _cosine(localized_vector, passage_vector))


def shortlist_by_cosine(
    engine: EmbeddingEngine,
    query_text: str,
    sources: Sequence[MergedSource],
    shortlist_size: int,
    *,
    localized_queries: Mapping[LanguageCode, str] | None = None,
) -> tuple[CosineScored, ...]:
    if not sources:
        return ()
    default_vector, localized_vectors = _embed_queries(
        engine, query_text, sources, localized_queries
    )
    passages = engine.embed(tuple(f"{item.title}\n{item.snippet}" for item in sources), "passage")
    cosines = [
        _best_cosine(default_vector, localized_vectors, source, vector)
        for source, vector in zip(sources, passages.vectors, strict=True)
    ]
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


def _normalize_payload_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [" ".join(line.split()) for line in normalized.split("\n")]
    return "\n".join(lines).strip()


def batch_request_cache_key(request: CompletionRequest) -> str:
    payload = {
        "system_prompt": _normalize_payload_text(request.system_prompt),
        "user_prompt": _normalize_payload_text(request.user_prompt),
        "temperature": request.temperature,
    }
    encoded = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _handle_batch_failure(
    context: RuntimeContext,
    error: LlmUnavailable | LlmInvalidOutput,
    verdicts: list[LlmVerdict | None],
    batch_start: int,
    total_count: int,
) -> tuple[LlmVerdict | None, ...] | None:
    retained = len(verdicts)
    unscored = total_count - retained
    context.logger.event(
        MODULE_ID,
        "WARNING",
        "llm_ranking_partial" if retained > 0 else "llm_ranking_unavailable",
        {
            "error": type(error).__name__,
            "batch_start": batch_start,
            "retained_count": retained,
            "unscored_count": unscored,
        },
    )
    if retained == 0:
        return None
    verdicts.extend([None] * unscored)
    return tuple(verdicts)


class LlmBatchScorer:
    def __init__(self, llm: LlmGateway) -> None:
        self._llm = llm
        self._cache: dict[str, tuple[LlmVerdict, ...]] = {}

    @property
    def cached_batch_count(self) -> int:
        return len(self._cache)

    def _score_batch(
        self,
        context: RuntimeContext,
        request: CompletionRequest,
        batch_start: int,
        batch_len: int,
    ) -> tuple[LlmVerdict, ...]:
        cache_key = batch_request_cache_key(request)
        cached = self._cache.get(cache_key)
        if cached is not None:
            context.logger.event(
                MODULE_ID,
                "INFO",
                "llm_ranking_batch_cache_hit",
                {
                    "batch_start": batch_start,
                    "batch_size": batch_len,
                    "payload_sha256": cache_key,
                },
            )
            return cached
        result = self._llm.complete(request, ScoreBatch)
        batch_verdicts = _verdicts_for_batch(result.value.scores, batch_len)
        self._cache[cache_key] = batch_verdicts
        return batch_verdicts

    def score(
        self,
        context: RuntimeContext,
        topic: TopicInput,
        shortlist: Sequence[CosineScored],
        batch_size: int,
    ) -> tuple[LlmVerdict | None, ...] | None:
        scoring_topic = as_scoring_topic(topic)
        verdicts: list[LlmVerdict | None] = []
        for start in range(0, len(shortlist), batch_size):
            context.cancel.raise_if_cancelled()
            batch = [item.source for item in shortlist[start : start + batch_size]]
            request = build_score_request(
                scoring_topic.canonical_title,
                scoring_topic.core_themes,
                batch,
                inclusion_criteria=scoring_topic.inclusion_criteria,
                exclusion_criteria=scoring_topic.exclusion_criteria,
            )
            try:
                verdicts.extend(self._score_batch(context, request, start, len(batch)))
            except (LlmUnavailable, LlmInvalidOutput) as error:
                return _handle_batch_failure(context, error, verdicts, start, len(shortlist))
        return tuple(verdicts)


def score_with_llm(
    context: RuntimeContext,
    llm: LlmGateway,
    topic: TopicInput,
    shortlist: Sequence[CosineScored],
    batch_size: int,
) -> tuple[LlmVerdict | None, ...] | None:
    return LlmBatchScorer(llm).score(context, topic, shortlist, batch_size)
