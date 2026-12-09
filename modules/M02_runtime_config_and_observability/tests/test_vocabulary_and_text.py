import pytest

from m02_runtime.api import char_script, dominant_script, slugify
from m02_runtime.contracts import (
    DEPTH_BUDGETS,
    LANGUAGE_SCRIPT,
    SUPPORTED_LANGUAGES,
    UNSPACED_SCRIPTS,
)


def test_depth_budgets_match_the_glossary() -> None:
    assert dict(DEPTH_BUDGETS) == {
        "quick": (15, 7),
        "standard": (40, 20),
        "deep": (100, 50),
        "mariana_deep": (250, 125),
    }


def test_supported_languages_are_the_33_codes_in_spec_order() -> None:
    assert SUPPORTED_LANGUAGES[:4] == ("en", "zh", "ru", "de")
    assert SUPPORTED_LANGUAGES[-3:] == ("ro", "hu", "uz")
    assert len(SUPPORTED_LANGUAGES) == 33
    assert len(set(SUPPORTED_LANGUAGES)) == 33


def test_every_language_has_a_writing_system() -> None:
    assert set(LANGUAGE_SCRIPT) == set(SUPPORTED_LANGUAGES)
    assert LANGUAGE_SCRIPT["uk"] == "cyrillic"
    assert LANGUAGE_SCRIPT["ur"] == "arabic"
    assert LANGUAGE_SCRIPT["mr"] == "devanagari"
    assert LANGUAGE_SCRIPT["ja"] == "kana"
    assert LANGUAGE_SCRIPT["am"] == "ethiopic"
    assert LANGUAGE_SCRIPT["sw"] == "latin"


def test_unspaced_scripts() -> None:
    assert frozenset({"han", "kana", "hangul", "thai"}) == UNSPACED_SCRIPTS


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Sistemas Híbridos de Busca: RAG offline!", "sistemas-hibridos-de-busca-rag-offline"),
        ("北亰", "beijing"),
        ("  --Hello__World--  ", "hello-world"),
        ("Поиск информации", "poisk-informatsii"),
    ],
)
def test_slugify_transliterates_and_joins_with_dashes(text: str, expected: str) -> None:
    assert slugify(text) == expected


def test_slugify_cuts_to_max_length_without_trailing_dash() -> None:
    slug = slugify("abc def ghi", max_length=4)
    assert slug == "abc"
    assert len(slugify("word " * 40)) <= 72


def test_slugify_falls_back_to_a_hash_for_text_without_letters() -> None:
    assert slugify("!!!") == "topic-e84c538e"
    assert slugify("") == "topic-e3b0c442"


@pytest.mark.parametrize(
    ("character", "expected"),
    [
        ("a", "latin"),
        ("Ж", "cyrillic"),
        ("λ", "greek"),
        ("ب", "arabic"),
        ("क", "devanagari"),
        ("ক", "bengali"),
        ("த", "tamil"),
        ("ก", "thai"),
        ("\u1200", "ethiopic"),
        ("中", "han"),
        ("か", "kana"),
        ("カ", "kana"),
        ("한", "hangul"),
        ("े", "devanagari"),
        ("\U00020000", "han"),
    ],
)
def test_char_script_maps_letters_to_writing_systems(character: str, expected: str) -> None:
    assert char_script(character) == expected


@pytest.mark.parametrize("character", ["1", " ", "!", "・", "א", "\u00d7"])
def test_char_script_ignores_non_letters_and_unknown_systems(character: str) -> None:
    assert char_script(character) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Поиск", "cyrillic"),
        ("検索する", "kana"),
        ("بحث", "arabic"),
        ("खोज", "devanagari"),
        ("ค้นหา", "thai"),
        ("检索系统", "han"),
        ("RAG 検索する system", "kana"),
        ("Search Поиск engine", "latin"),
        ("שלום 123", None),
        ("", None),
    ],
)
def test_dominant_script(text: str, expected: str | None) -> None:
    assert dominant_script(text) == expected
