import unicodedata

from m02_runtime.api import char_script
from m02_runtime.contracts import UNSPACED_SCRIPTS

ARABIC_REMOVED_CODES: frozenset[int] = frozenset({*range(0x064B, 0x0653), 0x0670, 0x0640})
TOKEN_CATEGORY_PREFIXES: frozenset[str] = frozenset({"L", "N"})
TOKEN_CATEGORIES: frozenset[str] = frozenset({"Co", "Mn", "Mc"})


def _spaced_character(char: str) -> str:
    if ord(char) in ARABIC_REMOVED_CODES:
        return ""
    if char_script(char) in UNSPACED_SCRIPTS:
        return f" {char} "
    return char


def search_form(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text.replace("\x00", " "))
    return "".join(_spaced_character(char) for char in normalized)


def is_token_character(char: str) -> bool:
    category = unicodedata.category(char)
    return category[0] in TOKEN_CATEGORY_PREFIXES or category in TOKEN_CATEGORIES


def keyword_phrases(query_text: str) -> tuple[str, ...]:
    phrases: list[str] = []
    for word in query_text.split():
        form = " ".join(search_form(word).split())
        if not any(is_token_character(char) for char in form):
            continue
        phrases.append('"' + form.replace('"', '""') + '"')
    return tuple(phrases)


def keyword_match_expression(query_text: str) -> str | None:
    phrases = keyword_phrases(query_text)
    return " OR ".join(phrases) if phrases else None
