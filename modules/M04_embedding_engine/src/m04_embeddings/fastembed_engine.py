from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import override

from fastembed import TextEmbedding
from tokenizers import Tokenizer

from m02_runtime.api import RuntimeContext
from m04_embeddings.contracts import EmbeddingBatch, EmbeddingEngine, EmbeddingUsage
from m04_embeddings.vectors import floored_relevance

MODULE_ID: str = "M04"


@dataclass(frozen=True)
class LoadedModel:
    model_id: str
    dimensions: int
    folder: Path
    text_embedding: TextEmbedding
    tokenizer: Tokenizer


class FastEmbedEngine(EmbeddingEngine):
    def __init__(
        self,
        loaded: LoadedModel,
        cosine_floor: float,
        context: RuntimeContext,
    ) -> None:
        self._loaded = loaded
        self._cosine_floor = cosine_floor
        self._context = context

    @property
    @override
    def model_id(self) -> str:
        return self._loaded.model_id

    @property
    @override
    def dimensions(self) -> int:
        return self._loaded.dimensions

    @property
    def model_folder(self) -> Path:
        return self._loaded.folder

    @override
    def embed(self, texts: Sequence[str], usage: EmbeddingUsage) -> EmbeddingBatch:
        self._context.cancel.raise_if_cancelled()
        prefixed = [f"{usage}: {text}" for text in texts]
        vectors = (
            tuple(
                tuple(float(number) for number in vector)
                for vector in self._loaded.text_embedding.embed(prefixed)
            )
            if prefixed
            else ()
        )
        self._context.logger.event(
            MODULE_ID,
            "INFO",
            "embed_batch",
            {"model_id": self.model_id, "usage": usage, "texts": len(prefixed)},
        )
        return EmbeddingBatch(
            model_id=self.model_id,
            dimensions=self.dimensions,
            vectors=vectors,
        )

    @override
    def count_tokens(self, text: str) -> int:
        return len(self._loaded.tokenizer.encode(text, add_special_tokens=False).ids)

    @override
    def relevance(self, cosine: float) -> float:
        return floored_relevance(cosine, self._cosine_floor)
