from pathlib import Path

import pytest

from m02_runtime.api import open_runtime
from m02_runtime.contracts import DEPTH_BUDGETS, DepthProfileName, LanguageCode, RuntimeOpenRequest
from m03_llm_gateway.api import FakeLlmGateway
from m05_query_planner.api import plan_brief
from m05_query_planner.contracts import EMPTY_PROMPT_MESSAGE, EmptyPrompt, ResearchPromptInput


@pytest.mark.parametrize("blank_prompt", ["", "   \t\n  "])
def test_empty_prompt_raises_without_calling_llm(tmp_path: Path, blank_prompt: str) -> None:
    llm = FakeLlmGateway(answers=(), reachable=False)
    with (
        open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context,
        pytest.raises(EmptyPrompt, match=EMPTY_PROMPT_MESSAGE),
    ):
        plan_brief(
            context,
            ResearchPromptInput(prompt_text=blank_prompt, depth_profile="quick"),
            llm,
        )
    assert llm.recorded_prompts == ()


@pytest.mark.parametrize("depth_profile", ["quick", "standard", "deep", "mariana_deep"])
def test_english_fallback_budgets_and_metadata(
    tmp_path: Path,
    depth_profile: DepthProfileName,
) -> None:
    llm = FakeLlmGateway(answers=(), reachable=False)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="  Hybrid retrieval systems for offline knowledge packs  ",
                depth_profile=depth_profile,
            ),
            llm,
        )
    expected_budget, expected_reserve = DEPTH_BUDGETS[depth_profile]
    assert brief.planning_mode == "deterministic_fallback"
    assert brief.prompt_language == "en"
    assert brief.canonical_title == "Hybrid retrieval systems for offline knowledge packs"
    assert brief.topic_slug == "hybrid-retrieval-systems-for-offline-knowledge-packs"
    assert brief.source_budget == expected_budget
    assert brief.reserve_budget == expected_reserve
    assert brief.core_themes == ("Hybrid retrieval systems", "offline knowledge packs")
    assert (brief.sub_questions, brief.inclusion_criteria, brief.exclusion_criteria) == (
        (),
        (),
        (),
    )


def test_english_fallback_query_suffixes(tmp_path: Path) -> None:
    llm = FakeLlmGateway(answers=(), reachable=False)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(prompt_text="Hybrid retrieval", depth_profile="quick"),
            llm,
        )
    assert len(brief.query_sets) == 1
    query_set = brief.query_sets[0]
    assert query_set.language == "en"
    assert query_set.academic_queries == (
        '"Hybrid retrieval"',
        '"Hybrid retrieval" survey',
        "Hybrid retrieval review",
    )
    assert query_set.book_queries == (
        "Hybrid retrieval",
        "Hybrid retrieval handbook",
        "Hybrid retrieval introduction",
    )
    assert query_set.web_queries == (
        '"Hybrid retrieval"',
        "Hybrid retrieval tutorial",
        "Hybrid retrieval discussion",
    )


def test_fallback_themes_keep_short_content_words_and_multiword_phrases(tmp_path: Path) -> None:
    llm = FakeLlmGateway(answers=(), reachable=False)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        sea_brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="Aquaculture and Farming of Sea Pineapple",
                depth_profile="quick",
            ),
            llm,
        )
        short_brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="RNA and DNA in sea ice with bio oil gas",
                depth_profile="quick",
            ),
            llm,
        )
    assert sea_brief.core_themes == ("Aquaculture", "Farming", "Sea Pineapple")
    assert "Pineapple" not in sea_brief.core_themes
    assert "Sea Pineapple" in sea_brief.core_themes
    assert short_brief.core_themes == ("RNA", "DNA", "sea ice", "bio oil gas")


def test_english_fallback_quotes_core_subject_phrase_in_academic_and_web_queries(
    tmp_path: Path,
) -> None:
    llm = FakeLlmGateway(answers=(), reachable=False)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        multi_brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="Aquaculture and Farming of Sea Pineapple",
                depth_profile="quick",
            ),
            llm,
        )
        single_brief = plan_brief(
            context,
            ResearchPromptInput(prompt_text="Aquaculture", depth_profile="quick"),
            llm,
        )
    multi_qs = multi_brief.query_sets[0]
    assert any('"Sea Pineapple"' in item for item in multi_qs.academic_queries)
    assert any('"Sea Pineapple"' in item for item in multi_qs.web_queries)
    for group in (multi_qs.academic_queries, multi_qs.book_queries, multi_qs.web_queries):
        assert len(group) == 3
        assert len({q.casefold() for q in group if q.strip()}) == 3
    single_qs = single_brief.query_sets[0]
    assert all('"' not in item for item in single_qs.academic_queries + single_qs.web_queries)


def test_invalid_llm_output_triggers_fallback(tmp_path: Path) -> None:
    llm = FakeLlmGateway(answers=("not json", "still bad", "{}"), max_attempts=3)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(prompt_text="AI ML", depth_profile="quick"),
            llm,
        )
    assert brief.planning_mode == "deterministic_fallback"
    assert brief.core_themes == ()


@pytest.mark.parametrize(
    ("prompt_text", "expected_lang"),
    [
        ("гибридный поиск", "ru"),
        ("البحث الهجين", "ar"),
        ("हाइब्रिड खोज", "hi"),
        ("υβριδική αναζήτηση", "el"),
        ("হাইব্রিড অনুসন্ধান", "bn"),
        ("கலப்பின தேடல்", "ta"),
        ("ድብልቅ ፍለጋ", "am"),
    ],
)
def test_non_latin_spaced_script_fallback(
    tmp_path: Path,
    prompt_text: str,
    expected_lang: LanguageCode,
) -> None:
    llm = FakeLlmGateway(answers=(), reachable=False)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(prompt_text=prompt_text, depth_profile="quick"),
            llm,
        )
    assert brief.prompt_language == expected_lang
    assert len(brief.query_sets) == 1
    assert brief.query_sets[0].academic_queries == (prompt_text,)
    assert brief.query_sets[0].book_queries == (prompt_text,)
    assert brief.query_sets[0].web_queries == (prompt_text,)


@pytest.mark.parametrize(
    ("prompt_text", "expected_lang"),
    [
        ("混合检索", "zh"),
        ("ハイブリッド検索", "ja"),
        ("하이브리드 검색", "ko"),
        ("การค้นหาแบบไฮบริด", "th"),
    ],
)
def test_unspaced_script_fallback_single_theme(
    tmp_path: Path,
    prompt_text: str,
    expected_lang: LanguageCode,
) -> None:
    llm = FakeLlmGateway(answers=(), reachable=False)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(prompt_text=prompt_text, depth_profile="quick"),
            llm,
        )
    assert brief.prompt_language == expected_lang
    assert brief.core_themes == (prompt_text,)


def test_latin_fallback_uses_configured_default_prompt_language(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "runtime_config.yaml").write_text(
        'schema_version: "2.0"\nbrief:\n  default_prompt_language: "pt"\n',
        encoding="utf-8",
    )
    llm = FakeLlmGateway(answers=(), reachable=False)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(prompt_text="busca hibrida", depth_profile="quick"),
            llm,
        )
    assert brief.prompt_language == "pt"
    assert brief.query_sets[0].academic_queries == ("busca hibrida",)
