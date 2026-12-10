import math
from collections.abc import Sequence


class VectorShapeError(ValueError):
    @classmethod
    def length_mismatch(cls, left_length: int, right_length: int) -> "VectorShapeError":
        return cls(f"vectors differ in length: {left_length} and {right_length}")


def clamp_unit(value: float) -> float:
    return min(1.0, max(0.0, value))


def l2_normalize(values: Sequence[float]) -> tuple[float, ...]:
    norm = math.sqrt(sum(number * number for number in values))
    if norm == 0.0:
        return tuple(0.0 for _ in values)
    return tuple(number / norm for number in values)


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right):
        raise VectorShapeError.length_mismatch(len(left), len(right))
    left_norm = math.sqrt(sum(number * number for number in left))
    right_norm = math.sqrt(sum(number * number for number in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    dot_product = sum(first * second for first, second in zip(left, right, strict=True))
    return dot_product / (left_norm * right_norm)


def floored_relevance(cosine: float, cosine_floor: float) -> float:
    return clamp_unit((cosine - cosine_floor) / (1.0 - cosine_floor))
