import json
from pathlib import Path

from m02_runtime.api import open_runtime
from m02_runtime.contracts import LanguageCode, RuntimeOpenRequest
from m03_llm_gateway.api import FakeLlmGateway
from m05_query_planner.api import plan_brief
from m05_query_planner.contracts import QuerySetDraft, ResearchPromptInput
from m05_query_planner.selftest.fixtures import (
    make_brief_draft_json,
    make_invalid_latin_japanese_draft,
    make_repair_json,
    make_valid_query_set_draft,
)


def test_batched_repair_fixes_missing_and_invalid_sets(tmp_path: Path) -> None:
    langs: tuple[LanguageCode, ...] = ("en", "ja", "ru")
    draft_json = make_brief_draft_json(
        prompt_language="en",
        language_order=langs,
        query_sets=(
            make_valid_query_set_draft("en"),
            make_invalid_latin_japanese_draft(),
        ),
    )
    repair_json = make_repair_json(
        (make_valid_query_set_draft("ja"), make_valid_query_set_draft("ru"))
    )
    llm = FakeLlmGateway(answers=(draft_json, repair_json))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="Hybrid retrieval",
                depth_profile="quick",
                search_languages=langs,
            ),
            llm,
        )
    assert len(llm.recorded_prompts) == 2
    assert tuple(item.language for item in brief.query_sets) == ("en", "ja", "ru")


def test_kanji_only_japanese_passes_without_repair(tmp_path: Path) -> None:
    ja_kanji = QuerySetDraft(
        language="ja",
        academic_queries=("情報検索論文", "情報検索研究", "情報検索評価"),
        book_queries=("情報検索入門", "情報検索基礎", "情報検索体系"),
        web_queries=("情報検索解説", "情報検索事例", "情報検索比較"),
    )
    draft_json = make_brief_draft_json(
        prompt_language="en",
        language_order=("en", "ja"),
        query_sets=(make_valid_query_set_draft("en"), ja_kanji),
    )
    llm = FakeLlmGateway(answers=(draft_json,))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="Information retrieval",
                depth_profile="quick",
                search_languages=("en", "ja"),
            ),
            llm,
        )
    assert len(llm.recorded_prompts) == 1
    assert tuple(item.language for item in brief.query_sets) == ("en", "ja")


def test_dropped_prompt_language_filled_by_fallback_and_logged(tmp_path: Path) -> None:
    langs: tuple[LanguageCode, ...] = ("en", "ru")
    draft_json = make_brief_draft_json(
        prompt_language="ru",
        language_order=langs,
        query_sets=(make_valid_query_set_draft("en"),),
    )
    llm = FakeLlmGateway(answers=(draft_json,))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="гибридный поиск",
                depth_profile="quick",
                search_languages=langs,
            ),
            llm,
        )
    assert brief.prompt_language == "ru"
    assert len(brief.query_sets) == 2
    assert brief.query_sets[1].language == "ru"
    assert brief.query_sets[1].academic_queries == ("гибридный поиск",)
    log_files = sorted((tmp_path / "app-runtime-logs").rglob("*.jsonl"))
    events = [
        json.loads(line)["event"]
        for log_file in log_files
        for line in log_file.read_text(encoding="utf-8").splitlines()
    ]
    assert "language_dropped" in events
    assert "prompt_language_fallback_filled" in events


def test_dropped_english_for_non_english_prompt_stays_dropped(tmp_path: Path) -> None:
    langs: tuple[LanguageCode, ...] = ("en", "ru")
    draft_json = make_brief_draft_json(
        prompt_language="ru",
        language_order=langs,
        query_sets=(make_valid_query_set_draft("ru"),),
    )
    repair_json = make_repair_json(())
    llm = FakeLlmGateway(answers=(draft_json, repair_json))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="гибридный поиск",
                depth_profile="quick",
                search_languages=langs,
            ),
            llm,
        )
    assert tuple(item.language for item in brief.query_sets) == ("ru",)


def test_dropped_english_prompt_language_filled_by_fallback(tmp_path: Path) -> None:
    langs: tuple[LanguageCode, ...] = ("en", "de")
    draft_json = make_brief_draft_json(
        prompt_language="en",
        language_order=langs,
        query_sets=(make_valid_query_set_draft("de"),),
    )
    llm = FakeLlmGateway(answers=(draft_json, make_repair_json(())))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="Hybrid retrieval",
                depth_profile="quick",
                search_languages=langs,
            ),
            llm,
        )
    assert tuple(item.language for item in brief.query_sets) == ("en", "de")
    assert brief.query_sets[0].academic_queries == (
        '"Hybrid retrieval"',
        '"Hybrid retrieval" survey',
        "Hybrid retrieval review",
    )


def test_repair_unavailable_keeps_call1_valid_sets(tmp_path: Path) -> None:
    langs: tuple[LanguageCode, ...] = ("en", "ja", "de")
    draft_json = make_brief_draft_json(
        prompt_language="en",
        language_order=langs,
        query_sets=(
            make_valid_query_set_draft("en"),
            make_invalid_latin_japanese_draft(),
            make_valid_query_set_draft("de"),
        ),
    )
    llm = FakeLlmGateway(answers=(draft_json,))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="Hybrid retrieval",
                depth_profile="quick",
                search_languages=langs,
            ),
            llm,
        )
    assert tuple(item.language for item in brief.query_sets) == ("en", "de")
