import math

import pytest

from m04_embeddings.contracts import DEFAULT_COSINE_FLOOR
from m04_embeddings.vectors import (
    VectorShapeError,
    clamp_unit,
    cosine_similarity,
    floored_relevance,
    l2_normalize,
)


def test_clamp_unit_bounds_values() -> None:
    assert clamp_unit(-0.5) == 0.0
    assert clamp_unit(0.0) == 0.0
    assert clamp_unit(0.3) == 0.3
    assert clamp_unit(1.0) == 1.0
    assert clamp_unit(1.7) == 1.0


def test_l2_normalize_returns_unit_vector() -> None:
    normalized = l2_normalize((3.0, 4.0))
    assert normalized == (0.6, 0.8)
    norm = math.sqrt(sum(number * number for number in normalized))
    assert abs(norm - 1.0) < 1e-9


def test_l2_normalize_of_zero_vector_stays_zero() -> None:
    assert l2_normalize((0.0, 0.0, 0.0)) == (0.0, 0.0, 0.0)


def test_cosine_similarity_of_identical_vectors_is_one() -> None:
    assert cosine_similarity((1.0, 0.0), (1.0, 0.0)) == 1.0


def test_cosine_similarity_of_opposite_vectors_is_minus_one() -> None:
    assert cosine_similarity((1.0, 0.0), (-1.0, 0.0)) == -1.0


def test_cosine_similarity_of_orthogonal_vectors_is_zero() -> None:
    assert cosine_similarity((1.0, 0.0), (0.0, 1.0)) == 0.0


def test_cosine_similarity_rejects_mismatched_lengths() -> None:
    with pytest.raises(VectorShapeError):
        cosine_similarity((1.0, 0.0), (1.0, 0.0, 0.0))


def test_floored_relevance_at_floor_is_zero() -> None:
    assert floored_relevance(DEFAULT_COSINE_FLOOR, DEFAULT_COSINE_FLOOR) == 0.0


def test_floored_relevance_below_floor_is_zero() -> None:
    assert floored_relevance(0.5, DEFAULT_COSINE_FLOOR) == 0.0
    assert floored_relevance(-1.0, DEFAULT_COSINE_FLOOR) == 0.0


def test_floored_relevance_above_floor_scales_linearly() -> None:
    assert floored_relevance(1.0, DEFAULT_COSINE_FLOOR) == pytest.approx(1.0)
    assert floored_relevance(0.85, DEFAULT_COSINE_FLOOR) == pytest.approx(0.5)
    assert floored_relevance(0.925, DEFAULT_COSINE_FLOOR) == pytest.approx(0.75)
    assert floored_relevance(0.5, 0.5) == 0.0
    assert floored_relevance(0.75, 0.5) == 0.5
    assert floored_relevance(1.0, 0.5) == 1.0
