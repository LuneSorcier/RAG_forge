import unicodedata
from itertools import groupby

from m02_runtime.api import char_script
from m02_runtime.contracts import UNSPACED_SCRIPTS, LanguageCode
from m05_query_planner.languages import expected_scripts_for

LATIN: str = "latin"
GREEK: str = "greek"
UNLISTED_SCRIPT: str = "unlisted"
MODIFIER_LETTER: str = "Lm"
EAST_ASIAN_SCRIPTS: frozenset[str] = frozenset({"han", "kana", "hangul"})
KOREAN_CODE: LanguageCode = "ko"

type ScriptRun = tuple[str, str]


def _letter_script(char: str) -> str | None:
    script = char_script(char)
    if script is not None:
        return script
    category = unicodedata.category(char)
    if category.startswith("L") and category != MODIFIER_LETTER:
        return UNLISTED_SCRIPT
    return None


def _split_tokens(text: str) -> tuple[str, ...]:
    normalized = unicodedata.normalize("NFKC", text)
    return tuple(
        "".join(
            char if unicodedata.category(char).startswith(("L", "M")) else " "
            for char in normalized
        ).split()
    )


def _script_runs(token: str) -> tuple[ScriptRun, ...]:
    scripted = [(script, char) for char in token if (script := _letter_script(char)) is not None]
    runs = (
        (script, "".join(char for _, char in pairs))
        for script, pairs in groupby(scripted, key=lambda pair: pair[0])
    )
    return tuple((script, text) for script, text in runs if not _is_greek_symbol(script, text))


def _is_greek_symbol(script: str, text: str) -> bool:
    return script == GREEK and len(text) == 1


def _is_embedded_term(latin_run: str) -> bool:
    return len(latin_run) == 1 or any(char.isupper() for char in latin_run)


def _is_mixed(token: str) -> bool:
    runs = _script_runs(token)
    other_scripts = {script for script, _ in runs} - {LATIN}
    latin_runs = [text for script, text in runs if script == LATIN]
    if len(other_scripts) > 1 and not other_scripts <= EAST_ASIAN_SCRIPTS:
        return True
    if not other_scripts or not latin_runs:
        return False
    if not other_scripts <= UNSPACED_SCRIPTS:
        return True
    return not all(_is_embedded_term(run) for run in latin_runs)


def mixed_script_token(text: str) -> str | None:
    return next((token for token in _split_tokens(text) if _is_mixed(token)), None)


def _allowed_scripts(language: LanguageCode) -> frozenset[str]:
    native: frozenset[str] = frozenset(expected_scripts_for(language)) | {LATIN}
    return native | EAST_ASIAN_SCRIPTS - {"kana"} if language == KOREAN_CODE else native


def _foreign_script_token(language: LanguageCode, text: str) -> str | None:
    allowed = _allowed_scripts(language)
    return next(
        (
            token
            for token in _split_tokens(text)
            if any(script not in allowed for script, _ in _script_runs(token))
        ),
        None,
    )


def script_purity_failure(language: LanguageCode, queries: tuple[str, ...]) -> str | None:
    for query in queries:
        mixed = mixed_script_token(query)
        if mixed is not None:
            return f"mixed_script_word '{mixed}'"
        foreign = _foreign_script_token(language, query)
        if foreign is not None:
            return f"foreign_script_word '{foreign}'"
    return None
