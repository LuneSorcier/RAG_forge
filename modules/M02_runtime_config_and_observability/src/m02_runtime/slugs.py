import hashlib
import re

from anyascii import anyascii

NON_SLUG_RUN: re.Pattern[str] = re.compile(r"[^a-z0-9]+")
DEFAULT_SLUG_LENGTH: int = 72
FALLBACK_HASH_LENGTH: int = 8


def slugify(text: str, max_length: int = DEFAULT_SLUG_LENGTH) -> str:
    transliterated = anyascii(text).lower()
    joined = NON_SLUG_RUN.sub("-", transliterated).strip("-")
    slug = joined[: max(max_length, 1)].rstrip("-")
    if slug:
        return slug
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"topic-{digest[:FALLBACK_HASH_LENGTH]}"
