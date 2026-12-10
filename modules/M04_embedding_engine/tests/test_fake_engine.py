import math

from m04_embeddings.contracts import E5_DIMENSIONS
from m04_embeddings.fake_engine import FakeEmbeddingEngine
from m04_embeddings.vectors import cosine_similarity


def test_fake_engine_reports_384_dimensions() -> None:
    engine = FakeEmbeddingEngine()
    assert engine.dimensions == E5_DIMENSIONS
    batch = engine.embed(["one", "two three"], "query")
    assert batch.dimensions == E5_DIMENSIONS
    assert len(batch.vectors[0]) == E5_DIMENSIONS
    assert len(batch.vectors[1]) == E5_DIMENSIONS


def test_fake_engine_vectors_have_unit_l2_norm() -> None:
    engine = FakeEmbeddingEngine()
    batch = engine.embed(["red apple tree", "blue river stone"], "passage")
    for vector in batch.vectors:
        norm = math.sqrt(sum(number * number for number in vector))
        assert abs(norm - 1.0) < 1e-9


def test_fake_engine_empty_text_is_zero_vector() -> None:
    engine = FakeEmbeddingEngine()
    batch = engine.embed([""], "query")
    assert batch.vectors == ((0.0,) * E5_DIMENSIONS,)
    assert batch.dimensions == E5_DIMENSIONS


def test_fake_engine_is_deterministic() -> None:
    engine = FakeEmbeddingEngine()
    first = engine.embed(["the quick brown fox"], "passage")
    second = engine.embed(["the quick brown fox"], "passage")
    assert first == second


def test_fake_engine_word_overlap_ordering() -> None:
    engine = FakeEmbeddingEngine()
    shared = engine.embed(["red apple tree", "red apple house"], "passage")
    distinct = engine.embed(["red apple tree", "blue river stone"], "passage")
    shared_similarity = cosine_similarity(shared.vectors[0], shared.vectors[1])
    distinct_similarity = cosine_similarity(distinct.vectors[0], distinct.vectors[1])
    assert shared_similarity > distinct_similarity


def test_fake_engine_accepts_empty_text_list() -> None:
    batch = FakeEmbeddingEngine().embed([], "query")
    assert batch.model_id == "fake-word-hash-384"
    assert batch.dimensions == E5_DIMENSIONS
    assert batch.vectors == ()


def test_fake_engine_count_tokens_of_empty_string_is_zero() -> None:
    assert FakeEmbeddingEngine().count_tokens("") == 0


def test_fake_engine_count_tokens_counts_words() -> None:
    assert FakeEmbeddingEngine().count_tokens("red apple tree") == 3


def test_fake_engine_relevance_clamps_to_unit_interval() -> None:
    engine = FakeEmbeddingEngine()
    assert engine.relevance(-0.5) == 0.0
    assert engine.relevance(0.0) == 0.0
    assert engine.relevance(0.3) == 0.3
    assert engine.relevance(1.0) == 1.0
    assert engine.relevance(1.7) == 1.0
