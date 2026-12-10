import hashlib
import re
from collections.abc import Sequence
from typing import override

from m04_embeddings.contracts import (
    E5_DIMENSIONS,
    EmbeddingBatch,
    EmbeddingEngine,
    EmbeddingUsage,
)
from m04_embeddings.vectors import clamp_unit, l2_normalize

FAKE_MODEL_ID: str = "fake-word-hash-384"
WORD_PATTERN: re.Pattern[str] = re.compile(r"\w+")


def _bucket_for_word(word: str) -> int:
    digest = hashlib.blake2b(word.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") % E5_DIMENSIONS


def _words(text: str) -> list[str]:
    return WORD_PATTERN.findall(text.lower())


def _hashed_vector(text: str) -> tuple[float, ...]:
    counts = [0.0] * E5_DIMENSIONS
    for word in _words(text):
        counts[_bucket_for_word(word)] += 1.0
    return l2_normalize(counts)


class FakeEmbeddingEngine(EmbeddingEngine):
    @property
    @override
    def model_id(self) -> str:
        return FAKE_MODEL_ID

    @property
    @override
    def dimensions(self) -> int:
        return E5_DIMENSIONS

    @override
    def embed(self, texts: Sequence[str], usage: EmbeddingUsage) -> EmbeddingBatch:
        _ = usage
        return EmbeddingBatch(
            model_id=FAKE_MODEL_ID,
            dimensions=E5_DIMENSIONS,
            vectors=tuple(_hashed_vector(text) for text in texts),
        )

    @override
    def count_tokens(self, text: str) -> int:
        return len(_words(text))

    @override
    def relevance(self, cosine: float) -> float:
        return clamp_unit(cosine)
