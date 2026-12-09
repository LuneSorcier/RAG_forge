import bisect
import unicodedata
from collections import Counter

from m02_runtime.contracts import ScriptName

SCRIPT_RANGES: tuple[tuple[int, int, ScriptName], ...] = (
    (0x0041, 0x024F, "latin"),
    (0x0250, 0x02AF, "latin"),
    (0x0370, 0x03FF, "greek"),
    (0x0400, 0x052F, "cyrillic"),
    (0x0600, 0x06FF, "arabic"),
    (0x0750, 0x077F, "arabic"),
    (0x08A0, 0x08FF, "arabic"),
    (0x0900, 0x097F, "devanagari"),
    (0x0980, 0x09FF, "bengali"),
    (0x0B80, 0x0BFF, "tamil"),
    (0x0E00, 0x0E7F, "thai"),
    (0x1100, 0x11FF, "hangul"),
    (0x1200, 0x139F, "ethiopic"),
    (0x1C80, 0x1C8F, "cyrillic"),
    (0x1E00, 0x1EFF, "latin"),
    (0x1F00, 0x1FFF, "greek"),
    (0x2C60, 0x2C7F, "latin"),
    (0x2D80, 0x2DDF, "ethiopic"),
    (0x2DE0, 0x2DFF, "cyrillic"),
    (0x2E80, 0x2FDF, "han"),
    (0x3040, 0x309F, "kana"),
    (0x30A0, 0x30FA, "kana"),
    (0x30FC, 0x30FF, "kana"),
    (0x3130, 0x318F, "hangul"),
    (0x31F0, 0x31FF, "kana"),
    (0x3400, 0x4DBF, "han"),
    (0x4E00, 0x9FFF, "han"),
    (0xA640, 0xA69F, "cyrillic"),
    (0xA720, 0xA7FF, "latin"),
    (0xA8E0, 0xA8FF, "devanagari"),
    (0xA960, 0xA97F, "hangul"),
    (0xAB00, 0xAB2F, "ethiopic"),
    (0xAC00, 0xD7FF, "hangul"),
    (0xF900, 0xFAFF, "han"),
    (0xFB50, 0xFDFF, "arabic"),
    (0xFE70, 0xFEFF, "arabic"),
    (0xFF66, 0xFF9F, "kana"),
    (0xFFA0, 0xFFDC, "hangul"),
    (0x20000, 0x3134F, "han"),
)
SCRIPT_MARK_CATEGORIES: frozenset[str] = frozenset({"Mn", "Mc"})


def _is_script_character(character: str) -> bool:
    category = unicodedata.category(character)
    return category.startswith("L") or category in SCRIPT_MARK_CATEGORIES


def _range_script(code_point: int) -> ScriptName | None:
    position = bisect.bisect_right(SCRIPT_RANGES, code_point, key=lambda entry: entry[0])
    if position == 0:
        return None
    start, end, script = SCRIPT_RANGES[position - 1]
    return script if start <= code_point <= end else None


def char_script(ch: str) -> ScriptName | None:
    if len(ch) != 1 or not _is_script_character(ch):
        return None
    return _range_script(ord(ch))


def dominant_script(text: str) -> ScriptName | None:
    letter_counts: Counter[ScriptName] = Counter()
    for character in text:
        if not unicodedata.category(character).startswith("L"):
            continue
        script = char_script(character)
        if script is not None:
            letter_counts[script] += 1
    if not letter_counts:
        return None
    if letter_counts["kana"] > 0:
        return "kana"
    return letter_counts.most_common(1)[0][0]
