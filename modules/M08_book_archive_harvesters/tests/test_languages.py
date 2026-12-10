from m02_runtime.contracts import SUPPORTED_LANGUAGES, LanguageCode
from m08_books_archives.languages import (
    ENGLISH_LANGUAGE_NAMES,
    MARC21_LANGUAGE_CODES,
    internet_archive_language_clause,
    open_library_language_clause,
    record_language,
    resolve_record_languages,
)

FORBIDDEN_TERMINOLOGY_CODES: frozenset[str] = frozenset({"zho", "deu", "fra", "nld", "ell", "ron"})


def test_tables_cover_all_33_languages() -> None:
    assert frozenset(MARC21_LANGUAGE_CODES) == frozenset(SUPPORTED_LANGUAGES)
    assert frozenset(ENGLISH_LANGUAGE_NAMES) == frozenset(SUPPORTED_LANGUAGES)
    assert len(set(MARC21_LANGUAGE_CODES.values())) == len(SUPPORTED_LANGUAGES)


def test_bibliographic_codes_never_terminology_forms() -> None:
    expected: dict[LanguageCode, str] = {
        "en": "eng",
        "zh": "chi",
        "ru": "rus",
        "de": "ger",
        "fr": "fre",
        "nl": "dut",
        "el": "gre",
        "ro": "rum",
        "tl": "tgl",
    }
    for code, marc in expected.items():
        assert MARC21_LANGUAGE_CODES[code] == marc
    assert not FORBIDDEN_TERMINOLOGY_CODES & set(MARC21_LANGUAGE_CODES.values())


def test_language_clauses() -> None:
    assert open_library_language_clause("ru") == "language:rus"
    assert internet_archive_language_clause("de") == "language:(ger OR German)"


def test_record_language_reading() -> None:
    assert record_language("/languages/rus") == "ru"
    assert record_language("English") == "en"
    assert record_language("zho") == "zh"
    assert record_language("swe") is None
    assert record_language("en-US") == "en"
    assert record_language("zh-Hans") == "zh"
    assert record_language("pt_BR") == "pt"
    assert record_language("xx-YY") is None
    assert resolve_record_languages(("eng", "rus"), "ru") == ("ru", True)
    assert resolve_record_languages(("fre",), "en") == ("fr", True)
    assert resolve_record_languages(("klingon",), "en") == (None, True)
    assert resolve_record_languages((), "ja") == ("ja", False)
