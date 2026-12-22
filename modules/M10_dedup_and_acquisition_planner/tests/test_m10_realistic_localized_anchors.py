from collections.abc import Mapping
from types import MappingProxyType

import pytest

from m02_runtime.contracts import LanguageCode
from m10_acquisition_planner.merging import deduplicate
from m10_acquisition_planner.scoring import CosineScored
from m10_acquisition_planner.selection import combine_scores
from m10_acquisition_planner.selftest.builders import candidate

COSINE = 0.7
PENALIZED = 0.315
SOCIOCRACY_CORE: tuple[str, ...] = (
    "Sociocracy and Implementation Studies in Governance",
    "Sociocracy",
    "Dynamic Governance",
)
SEA_PINEAPPLE_CORE: tuple[str, ...] = ("Aquaculture and Farming of Sea Pineapple",)
REALISTIC_QUERIES: Mapping[LanguageCode, str] = MappingProxyType(
    {
        "pt": "Sociocracia governança dinâmica estudos de implementação administração pública\n"
        "Manual de Implementação de Modelos Sociocráticos em Organizações\n"
        "como adaptar a sociocracia melhorias estruturais",
        "nl": "Sociocratie dynamisch besturen implementatiestudies openbaar bestuur\n"
        "Sociocratie als besturingsmodel voor moderne organisaties\n"
        "Organisatieontwerp en besluitvorming op basis van gelijkwaardigheid",
        "de": "Soziokratie dynamische Regelung Implementierungsforschung öffentliche Verwaltung\n"
        "Regierungen die Soziokratie als Governance-Modell nutzen\n"
        "Handbuch zur Implementierung soziokratischer Strukturen",
        "fr": "Sociocratie gouvernance dynamique études d'implémentation administration publique\n"
        "études d'implémentation de la sociocratie dans le secteur public\n"
        "adaptation et amélioration de la sociocratie en entreprise",
        "es": "Sociocracia gobernanza dinámica estudios de implementación administración pública\n"
        "gobiernos que utilizan sociocracia modelo organizativo\n"
        "Estructuras de Toma de Decisiones por Consentimiento",
        "zh": "社会民主管理 共识决策\n社会民主管理 组织实施",
        "ar": "السوسيوقراطية الحوكمة الديناميكية في المؤسسات\nدليل تطبيق السوسيوقراطية في الإدارة",
        "ru": "Социократия динамическое управление исследования внедрения\n"
        "Социократия: Динамическое управление организацией",
    }
)


def _score(
    title: str,
    language: LanguageCode,
    core: tuple[str, ...],
    localized: Mapping[LanguageCode, str],
    prompt_language: LanguageCode = "en",
) -> float:
    source = deduplicate(
        (
            candidate(
                title, "https://example.org/probe", language=language, abstract_or_snippet=title
            ),
        )
    )[0]
    ranked = combine_scores(
        (CosineScored(source=source, cosine_score=COSINE),),
        None,
        anchor_texts=core,
        localized_anchor_texts=localized,
        prompt_language=prompt_language,
    )
    return ranked[0].semantic_score


@pytest.mark.parametrize(
    ("language", "title"),
    [
        ("pt", "Sociocracia: um guia prático para organizações"),
        ("nl", "Sociocratie in de praktijk van zorginstellingen"),
        ("nl", "Sociocratie: De organisatie van de besluitvorming"),
        ("de", "Soziokratie im Unternehmen einführen"),
        ("fr", "La sociocratie au quotidien des associations"),
        ("es", "Sociocracia en la práctica comunitaria"),
        ("zh", "社会民主管理在企业中的实践"),
        ("ar", "السوسيوقراطية في المدارس العربية"),
        ("ru", "Социократия в российских компаниях"),
    ],
)
def test_on_topic_title_matches_multi_word_localized_queries(
    language: LanguageCode, title: str
) -> None:
    assert _score(title, language, SOCIOCRACY_CORE, REALISTIC_QUERIES) == pytest.approx(COSINE)


@pytest.mark.parametrize(
    ("language", "title"),
    [
        ("pt", "Receitas tradicionais de bolo de cenoura para como fazer em casa"),
        ("nl", "Recepten voor appeltaart als dessert op basis van boter"),
        ("de", "Rezepte zur Zubereitung von Kuchen, die als Dessert dienen"),
        ("fr", "Recettes de cuisine dans la tradition de la Provence"),
        ("es", "Recetas que preparan las abuelas por Navidad"),
        ("zh", "红烧肉的家常做法"),
        ("ar", "وصفات الطبخ في المنزل"),
        ("ru", "Рецепты домашнего борща"),
    ],
)
def test_off_topic_title_fails_multi_word_localized_queries(
    language: LanguageCode, title: str
) -> None:
    assert _score(title, language, SOCIOCRACY_CORE, REALISTIC_QUERIES) == pytest.approx(PENALIZED)


def test_two_terms_of_one_long_localized_query_are_enough() -> None:
    localized: dict[LanguageCode, str] = {
        "nl": "Consentbesluitvorming organisatorisch ontwerp empirische evaluatie"
    }
    on_topic = "Consentbesluitvorming: een evaluatie"
    one_term = "Evaluatie van appeltaart"
    assert _score(on_topic, "nl", SOCIOCRACY_CORE, localized) == pytest.approx(COSINE)
    assert _score(one_term, "nl", SOCIOCRACY_CORE, localized) == pytest.approx(PENALIZED)


@pytest.mark.parametrize(
    ("language", "anchor", "title", "expected"),
    [
        ("ja", "マボヤ", "マボヤの養殖技術", COSINE),
        ("ja", "ホヤ", "ホヤの生態", COSINE),
        ("zh", "海鞘", "海鞘养殖技术", COSINE),
        ("ja", "マボヤ", "家庭料理のレシピ", PENALIZED),
        ("zh", "海鞘", "红烧肉的家常做法", PENALIZED),
    ],
)
def test_short_non_latin_single_term_anchor_is_kept(
    language: LanguageCode, anchor: str, title: str, expected: float
) -> None:
    score = _score(title, language, SEA_PINEAPPLE_CORE, {language: anchor})
    assert score == pytest.approx(expected)


@pytest.mark.parametrize("prompt_language", ["en", "pt"])
@pytest.mark.parametrize(
    "title", ["Pineapple Farming in Costa Rica", "Freshwater Tilapia Aquaculture"]
)
def test_queries_in_the_core_language_do_not_loosen_core_matching(
    title: str, prompt_language: LanguageCode
) -> None:
    localized: dict[LanguageCode, str] = {
        "en": "Sea pineapple aquaculture farming techniques\n"
        "Handbook of sea pineapple farming\n"
        "sea pineapple aquaculture market"
    }
    score = _score(title, "en", SEA_PINEAPPLE_CORE, localized, prompt_language)
    assert score == pytest.approx(PENALIZED)


@pytest.mark.parametrize(
    ("language", "queries", "on_topic", "off_topic"),
    [
        (
            "pl",
            "Socjokracja zarządzanie dynamiczne badania wdrożeniowe\n"
            "Wdrażanie alternatywnych modeli zarządzania w sektorze publicznym\n"
            "Socjokracja: Dynamiczne zarządzanie organizacją\n"
            "Podręcznik wdrażania modeli partycypacyjnych\n"
            "rządy i struktury wykorzystujące socjokrację\n"
            "badania nad wdrażaniem socjokracji w administracji\n"
            "adaptacja i ulepszanie modeli zespołowych",
            "Socjokracja w praktyce szkolnej",
            "Kolekcja modeli samochodów",
        ),
        (
            "hi",
            "समाजतंत्र गतिशील शासन कार्यान्वयन अध्ययन\nसंगठनों में समाजतंत्र शासन की मार्गदर्शिका",
            "समाजतंत्र का परिचय",
            "घर पर आसन सीखने की विधि",
        ),
    ],
)
def test_consensus_survives_inflection_and_combining_marks(
    language: LanguageCode, queries: str, on_topic: str, off_topic: str
) -> None:
    localized: dict[LanguageCode, str] = {language: queries}
    assert _score(on_topic, language, SOCIOCRACY_CORE, localized) == pytest.approx(COSINE)
    assert _score(off_topic, language, SOCIOCRACY_CORE, localized) == pytest.approx(PENALIZED)
