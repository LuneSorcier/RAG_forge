import math
from collections.abc import Sequence
from dataclasses import dataclass
from types import MappingProxyType

from m02_runtime.contracts import LanguageCode
from m04_embeddings.contracts import EmbeddingEngine
from m05_query_planner.contracts import LocalizedQuerySet

TOPIC_SAMPLE_COUNT: int = 5
TOPIC_TOP_K: int = 2
OFF_TOPIC_CODE: str = "REJECTED_OFF_TOPIC"


@dataclass(frozen=True)
class TopicVerdict:
    relevance: float
    passed: bool


def topic_query_text(canonical_title: str, core_themes: Sequence[str]) -> str:
    return "\n".join((canonical_title, *core_themes))


def localized_topic_queries(
    query_sets: Sequence[LocalizedQuerySet],
) -> MappingProxyType[LanguageCode, str]:
    by_language: dict[LanguageCode, str] = {}
    for query_set in query_sets:
        terms = tuple(
            dict.fromkeys(
                cleaned
                for raw in (*query_set.academic_queries, *query_set.web_queries)
                if (cleaned := raw.strip())
            )
        )
        if terms:
            by_language[query_set.language] = "\n".join(terms)
    return MappingProxyType(by_language)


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


def _score_against_query(
    engine: EmbeddingEngine,
    query_vector: Sequence[float],
    passage_vectors: Sequence[Sequence[float]],
) -> float:
    scores = sorted(
        (_chunk_relevance(engine, query_vector, vector) for vector in passage_vectors),
        reverse=True,
    )
    top_scores = scores[:TOPIC_TOP_K]
    return sum(top_scores) / len(top_scores)


def topic_relevance(
    engine: EmbeddingEngine,
    query_text: str,
    chunk_texts: Sequence[str],
    extra_queries: Sequence[str] = (),
) -> float:
    passages = _sample_chunks(chunk_texts, TOPIC_SAMPLE_COUNT)
    if not passages:
        return 0.0
    queries = tuple(dict.fromkeys(q for q in (query_text, *extra_queries) if q.strip()))
    if not queries:
        return 0.0
    query_vectors = engine.embed(queries, "query").vectors
    passage_vectors = engine.embed(passages, "passage").vectors
    return max(_score_against_query(engine, q_vec, passage_vectors) for q_vec in query_vectors)


def check_topic(
    engine: EmbeddingEngine,
    query_text: str,
    chunk_texts: Sequence[str],
    minimum: float,
    extra_queries: Sequence[str] = (),
) -> TopicVerdict:
    relevance = topic_relevance(engine, query_text, chunk_texts, extra_queries)
    return TopicVerdict(relevance=relevance, passed=relevance >= minimum)
