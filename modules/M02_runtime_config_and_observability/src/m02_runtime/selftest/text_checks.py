from m02_runtime.contracts import DEPTH_BUDGETS
from m02_runtime.scripts import dominant_script
from m02_runtime.selftest.report import SelfTestCheck
from m02_runtime.slugs import slugify

DEPTH_SENTENCE: str = (
    "Depth Profiles: Quick 15, Standard 40, Deep 100, Mariana Deep 250 sources, "
    "with 7, 20, 50 and 125 reserves"
)
LATIN_SLUG_TEXT: str = "Sistemas Híbridos de Busca: RAG offline!"
LATIN_SLUG_EXPECTED: str = "sistemas-hibridos-de-busca-rag-offline"
HAN_SLUG_TEXT: str = "北亰"
HAN_SLUG_EXPECTED: str = "beijing"
LATIN_SLUG_SENTENCE: str = (
    'The folder name for "Sistemas Híbridos de Busca: RAG offline!" is '
    "sistemas-hibridos-de-busca-rag-offline"
)
HAN_SLUG_SENTENCE: str = (
    'The folder name for "北亰" is beijing, spelled in Latin letters instead of a code'
)
SCRIPT_SAMPLES: tuple[tuple[str, str], ...] = (
    ("Поиск", "cyrillic"),
    ("検索する", "kana"),
    ("بحث", "arabic"),
    ("खोज", "devanagari"),
    ("ค้นหา", "thai"),
)
SCRIPT_SENTENCE: str = (
    'The writing systems of "Поиск", "検索する", "بحث", "खोज" and "ค้นหา" are recognised '
    "as Cyrillic, Japanese, Arabic, Devanagari and Thai"
)


def check_depth_profiles() -> SelfTestCheck:
    expected = {
        "quick": (15, 7),
        "standard": (40, 20),
        "deep": (100, 50),
        "mariana_deep": (250, 125),
    }
    actual = dict(DEPTH_BUDGETS)
    return SelfTestCheck(
        sentence=DEPTH_SENTENCE,
        passed=actual == expected,
        expected=str(expected),
        actual=str(actual),
    )


def check_latin_slug() -> SelfTestCheck:
    actual = slugify(LATIN_SLUG_TEXT)
    return SelfTestCheck(
        sentence=LATIN_SLUG_SENTENCE,
        passed=actual == LATIN_SLUG_EXPECTED,
        expected=LATIN_SLUG_EXPECTED,
        actual=actual,
    )


def check_han_slug() -> SelfTestCheck:
    actual = slugify(HAN_SLUG_TEXT)
    return SelfTestCheck(
        sentence=HAN_SLUG_SENTENCE,
        passed=actual == HAN_SLUG_EXPECTED,
        expected=HAN_SLUG_EXPECTED,
        actual=actual,
    )


def check_writing_systems() -> SelfTestCheck:
    expected = [script for _, script in SCRIPT_SAMPLES]
    actual = [str(dominant_script(word)) for word, _ in SCRIPT_SAMPLES]
    return SelfTestCheck(
        sentence=SCRIPT_SENTENCE,
        passed=actual == expected,
        expected=", ".join(expected),
        actual=", ".join(actual),
    )
