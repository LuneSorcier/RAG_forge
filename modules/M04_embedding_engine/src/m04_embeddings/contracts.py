import builtins
import math
from collections.abc import Sequence
from typing import Literal, Protocol, Self

from pydantic import BaseModel, Field, field_validator, model_validator

__all__ = (
    "DEFAULT_COSINE_FLOOR",
    "DEFAULT_MODEL_ID",
    "E5_DIMENSIONS",
    "MODEL_UNAVAILABLE_MESSAGE",
    "EmbeddingBatch",
    "EmbeddingEngine",
    "EmbeddingModelUnavailable",
    "EmbeddingUsage",
    "EmbeddingsSettings",
)

type EmbeddingUsage = Literal["query", "passage"]

DEFAULT_MODEL_ID: str = "intfloat/multilingual-e5-small"
DEFAULT_COSINE_FLOOR: float = 0.85
E5_DIMENSIONS: int = 384
MODEL_UNAVAILABLE_MESSAGE: str = "embedding model not available"
MIN_PRINTABLE_ASCII: int = 32


class EmbeddingsSettingsError(ValueError):
    @classmethod
    def blank_model_id(cls) -> Self:
        return cls("model_id must not be blank")

    @classmethod
    def control_characters(cls) -> Self:
        return cls("model_id must not contain control characters")

    @classmethod
    def boolean_floor(cls) -> Self:
        return cls("cosine_floor must be a number, not a boolean")


class EmbeddingBatchError(ValueError):
    @classmethod
    def wrong_length(cls, position: int, length: int, dimensions: int) -> Self:
        return cls(f"vector {position} has {length} numbers, expected {dimensions}")

    @classmethod
    def not_finite(cls, position: int) -> Self:
        return cls(f"vector {position} contains a value that is not a finite number")


class EmbeddingsSettings(BaseModel, frozen=True, extra="forbid"):
    model_id: str = Field(
        default=DEFAULT_MODEL_ID,
        min_length=1,
        description="fastembed model name used for every embedding in the app",
    )
    cosine_floor: float = Field(
        default=DEFAULT_COSINE_FLOOR,
        ge=0.0,
        lt=1.0,
        allow_inf_nan=False,
        description="Cosine at or below which relevance is 0, calibrated by ticket 04",
    )

    @field_validator("model_id")
    @classmethod
    def _validate_model_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise EmbeddingsSettingsError.blank_model_id()
        if any(ord(char) < MIN_PRINTABLE_ASCII for char in cleaned):
            raise EmbeddingsSettingsError.control_characters()
        return cleaned

    @field_validator("cosine_floor", mode="before")
    @classmethod
    def _reject_boolean_floor(cls, value: object) -> object:
        if isinstance(value, bool):
            raise EmbeddingsSettingsError.boolean_floor()
        return value


class EmbeddingBatch(BaseModel, frozen=True, extra="forbid"):
    model_id: str = Field(description="Model that produced the vectors")
    dimensions: int = Field(ge=1, description="Number of floats in every vector")
    vectors: tuple[tuple[float, ...], ...] = Field(
        description="One vector per input text, in input order"
    )

    @model_validator(mode="after")
    def _check_vector_shapes(self) -> Self:
        for position, vector in enumerate(self.vectors):
            if len(vector) != self.dimensions:
                raise EmbeddingBatchError.wrong_length(position, len(vector), self.dimensions)
            if not all(math.isfinite(number) for number in vector):
                raise EmbeddingBatchError.not_finite(position)
        return self


class EmbeddingModelUnavailable(builtins.Exception):
    def __init__(self, model_id: str) -> None:
        super().__init__(f"{MODEL_UNAVAILABLE_MESSAGE}: {model_id}")
        self.model_id = model_id


class EmbeddingEngine(Protocol):
    @property
    def model_id(self) -> str: ...

    @property
    def dimensions(self) -> int: ...

    def embed(self, texts: Sequence[str], usage: EmbeddingUsage) -> EmbeddingBatch: ...

    def count_tokens(self, text: str) -> int: ...

    def relevance(self, cosine: float) -> float: ...
