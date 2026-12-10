import pytest
from pydantic import ValidationError

from m04_embeddings.contracts import EmbeddingBatch


def test_embedding_batch_accepts_well_formed_vectors() -> None:
    batch = EmbeddingBatch(
        model_id="fake-word-hash-384",
        dimensions=2,
        vectors=((1.0, 0.0), (0.0, 1.0)),
    )
    assert batch.model_id == "fake-word-hash-384"
    assert batch.dimensions == 2
    assert batch.vectors == ((1.0, 0.0), (0.0, 1.0))


def test_embedding_batch_rejects_wrong_vector_length() -> None:
    with pytest.raises(ValidationError):
        EmbeddingBatch(model_id="fake", dimensions=2, vectors=((1.0, 0.0, 0.0),))


def test_embedding_batch_rejects_nan_vector() -> None:
    with pytest.raises(ValidationError):
        EmbeddingBatch(model_id="fake", dimensions=1, vectors=((float("nan"),),))


def test_embedding_batch_rejects_infinite_vector() -> None:
    with pytest.raises(ValidationError):
        EmbeddingBatch(model_id="fake", dimensions=1, vectors=((float("inf"),),))


def test_embedding_batch_rejects_negative_infinite_vector() -> None:
    with pytest.raises(ValidationError):
        EmbeddingBatch(model_id="fake", dimensions=1, vectors=((float("-inf"),),))


def test_embedding_batch_rejects_empty_vector_with_positive_dimensions() -> None:
    with pytest.raises(ValidationError):
        EmbeddingBatch(model_id="fake", dimensions=2, vectors=((),))
