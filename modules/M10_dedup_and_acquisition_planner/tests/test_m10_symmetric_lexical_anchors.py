import pytest

from m02_runtime.contracts import LanguageCode
from m10_acquisition_planner.merging import deduplicate
from m10_acquisition_planner.scoring import CosineScored
from m10_acquisition_planner.selection import (
    LEXICAL_ANCHOR_PENALTY_FACTOR,
    combine_scores,
)
from m10_acquisition_planner.selftest.builders import candidate

COSINE = 0.7
PENALIZED = 0.315
CORE_ANCHORS: tuple[str, ...] = (
    "Sociocracy and Dynamic Governance for Organizations",
    "Sociocracy",
    "dynamic governance",
    "consent decision making",
)


def _scored(title: str, language: LanguageCode | None) -> CosineScored:
    merged = deduplicate(
        (
            candidate(
                title,
                "https://example.org/anchor-probe",
                language=language,
                abstract_or_snippet=title,
            ),
        )
    )
    return CosineScored(source=merged[0], cosine_score=COSINE)


def _embedding_only_score(
    title: str,
    language: LanguageCode | None,
    localized: dict[LanguageCode, str],
    prompt_language: LanguageCode | None = "en",
) -> float:
    ranked = combine_scores(
        (_scored(title, language),),
        None,
        anchor_texts=CORE_ANCHORS,
        localized_anchor_texts=localized,
        prompt_language=prompt_language,
    )
    return ranked[0].semantic_score


def test_penalized_constant_matches_penalty_factor() -> None:
    assert pytest.approx(COSINE * LEXICAL_ANCHOR_PENALTY_FACTOR) == PENALIZED


def test_single_word_core_theme_anchor_keeps_english_title_unpenalized() -> None:
    title = "Many Voices One Song: Shared Power with Sociocracy"
    assert _embedding_only_score(title, "en", {}) == pytest.approx(COSINE)


def test_english_off_topic_title_is_still_penalized() -> None:
    title = "Pineapple Farming in Costa Rica"
    assert _embedding_only_score(title, "en", {}) == pytest.approx(PENALIZED)


@pytest.mark.parametrize(
    ("language", "anchor", "title"),
    [
        ("pt", "Sociocracia", "Sociocracia: um guia prático para organizações"),
        ("nl", "Sociocratie", "Sociocratie in de praktijk van zorginstellingen"),
        ("de", "Soziokratie", "Soziokratie im Unternehmen einführen"),
        ("fr", "Sociocratie", "La sociocratie au quotidien des associations"),
        ("es", "Sociocracia", "Sociocracia en la práctica comunitaria"),
    ],
)
def test_latin_localized_candidate_matches_its_own_language_anchor(
    language: LanguageCode, anchor: str, title: str
) -> None:
    localized: dict[LanguageCode, str] = {language: f"{anchor}\n{anchor} tomada consentimento"}
    assert _embedding_only_score(title, language, localized) == pytest.approx(COSINE)


def test_latin_localized_off_topic_candidate_is_penalized() -> None:
    localized: dict[LanguageCode, str] = {"pt": "Sociocracia\nsociocracia governança dinâmica"}
    title = "Receitas tradicionais de bolo de cenoura"
    assert _embedding_only_score(title, "pt", localized) == pytest.approx(PENALIZED)


def test_localized_candidate_may_also_match_core_anchor() -> None:
    localized: dict[LanguageCode, str] = {"pt": "Sociocracia"}
    title = "Sociocracy na escola pública brasileira"
    assert _embedding_only_score(title, "pt", localized) == pytest.approx(COSINE)


@pytest.mark.parametrize(
    ("language", "anchor", "title"),
    [
        ("zh", ("社会民主管理", "社会民主管理 共识决策"), "红烧肉的家常做法"),
        ("ar", ("السوسيوقراطية", "الحوكمة الديناميكية"), "وصفات الطبخ المنزلي السهلة"),
        ("ru", ("Социократия", "динамическое управление"), "Рецепты домашнего борща"),
    ],
)
def test_non_latin_off_topic_candidate_receives_penalty(
    language: LanguageCode, anchor: tuple[str, ...], title: str
) -> None:
    localized: dict[LanguageCode, str] = {language: "\n".join(anchor)}
    assert _embedding_only_score(title, language, localized) == pytest.approx(PENALIZED)


@pytest.mark.parametrize(
    ("language", "anchor", "title"),
    [
        ("zh", ("社会民主管理", "社会民主管理 共识决策"), "社会民主管理在企业中的实践"),
        ("ar", ("السوسيوقراطية", "الحوكمة الديناميكية"), "السوسيوقراطية في المؤسسات العربية"),
        ("ru", ("Социократия", "динамическое управление"), "Социократия в российских компаниях"),
        ("ja", ("ソシオクラシー",), "ソシオクラシーによる組織運営の実践"),
    ],
)
def test_non_latin_on_topic_candidate_matches_localized_anchor(
    language: LanguageCode, anchor: tuple[str, ...], title: str
) -> None:
    localized: dict[LanguageCode, str] = {language: "\n".join(anchor)}
    assert _embedding_only_score(title, language, localized) == pytest.approx(COSINE)


def test_non_latin_candidate_gets_no_script_bypass_against_core_anchors() -> None:
    title = "红烧肉的家常做法"
    score = _embedding_only_score(title, None, {}, prompt_language=None)
    assert score == pytest.approx(PENALIZED)


def test_foreign_language_without_localized_anchors_is_not_judged_lexically() -> None:
    title = "Receitas tradicionais de bolo de cenoura"
    assert _embedding_only_score(title, "pt", {}) == pytest.approx(COSINE)


def test_combine_scores_defaults_stay_backward_compatible() -> None:
    ranked = combine_scores((_scored("Sociocracy handbook", "en"),), None)
    assert ranked[0].semantic_score == pytest.approx(COSINE)
