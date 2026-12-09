import hashlib
import re
from typing import Self

from anyascii import anyascii

NON_SLUG_RUN: re.Pattern[str] = re.compile(r"[^a-z0-9]+")
DEFAULT_SLUG_LENGTH: int = 72
FALLBACK_HASH_LENGTH: int = 8


class SlugLengthError(ValueError):
    @classmethod
    def for_length(cls, max_length: int) -> Self:
        return cls(f"A folder name needs max_length of at least 1, got {max_length}")


def slugify(text: str, max_length: int = DEFAULT_SLUG_LENGTH) -> str:
    if max_length < 1:
        raise SlugLengthError.for_length(max_length)
    transliterated = anyascii(text).lower()
    joined = NON_SLUG_RUN.sub("-", transliterated).strip("-")
    slug = joined[:max_length].rstrip("-")
    if slug:
        return slug
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"topic-{digest[:FALLBACK_HASH_LENGTH]}"
