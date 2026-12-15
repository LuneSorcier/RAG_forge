import math
from collections.abc import Sequence
from dataclasses import dataclass

from m04_embeddings.contracts import EmbeddingEngine

TOPIC_SAMPLE_COUNT: int = 5
TOPIC_TOP_K: int = 2
OFF_TOPIC_CODE: str = "REJECTED_OFF_TOPIC"


@dataclass(frozen=True)
class TopicVerdict:
    relevance: float
    passed: bool


def topic_query_text(canonical_title: str, core_themes: Sequence[str]) -> str:
    return "\n".join((canonical_title, *core_themes))


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    norms = math.sqrt(sum(value * value for value in left)) * math.sqrt(
        sum(value * value for value in right)
    )
    if norms == 0.0:
        return 0.0
    return sum(first * second for first, second in zip(left, right, strict=True)) / norms


def _sample_chunks(chunk_texts: Sequence[str], max_count: int) -> tuple[str, ...]:
    total = len(chunk_texts)
    if total <= max_count:
        return tuple(chunk_texts)
    indices = [round(slot * (total - 1) / (max_count - 1)) for slot in range(max_count)]
    return tuple(chunk_texts[index] for index in indices)


def _chunk_relevance(
    engine: EmbeddingEngine, query_vector: Sequence[float], passage_vector: Sequence[float]
) -> float:
    score = engine.relevance(_cosine(query_vector, passage_vector))
    return 0.0 if math.isnan(score) else score


def topic_relevance(engine: EmbeddingEngine, query_text: str, chunk_texts: Sequence[str]) -> float:
    passages = _sample_chunks(chunk_texts, TOPIC_SAMPLE_COUNT)
    if not passages:
        return 0.0
    query_vector = engine.embed((query_text,), "query").vectors[0]
    passage_vectors = engine.embed(passages, "passage").vectors
    scores = sorted(
        (_chunk_relevance(engine, query_vector, vector) for vector in passage_vectors),
        reverse=True,
    )
    top_scores = scores[:TOPIC_TOP_K]
    return sum(top_scores) / len(top_scores)


def check_topic(
    engine: EmbeddingEngine, query_text: str, chunk_texts: Sequence[str], minimum: float
) -> TopicVerdict:
    relevance = topic_relevance(engine, query_text, chunk_texts)
    return TopicVerdict(relevance=relevance, passed=relevance >= minimum)
