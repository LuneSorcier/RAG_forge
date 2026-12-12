import math
from collections.abc import Sequence
from dataclasses import dataclass

from m04_embeddings.contracts import EmbeddingEngine

TOPIC_CHUNK_COUNT: int = 3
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


def _mean_vector(vectors: Sequence[Sequence[float]]) -> tuple[float, ...]:
    count = len(vectors)
    return tuple(sum(column) / count for column in zip(*vectors, strict=True))


def topic_relevance(engine: EmbeddingEngine, query_text: str, chunk_texts: Sequence[str]) -> float:
    passages = tuple(chunk_texts[:TOPIC_CHUNK_COUNT])
    if not passages:
        return 0.0
    query_vector = engine.embed((query_text,), "query").vectors[0]
    passage_vectors = engine.embed(passages, "passage").vectors
    relevance = engine.relevance(_cosine(query_vector, _mean_vector(passage_vectors)))
    return 0.0 if math.isnan(relevance) else relevance


def check_topic(
    engine: EmbeddingEngine, query_text: str, chunk_texts: Sequence[str], minimum: float
) -> TopicVerdict:
    relevance = topic_relevance(engine, query_text, chunk_texts)
    return TopicVerdict(relevance=relevance, passed=relevance >= minimum)
