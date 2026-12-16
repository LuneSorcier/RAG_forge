import hashlib
import json
from pathlib import Path

import pytest

from m02_runtime.api import open_runtime
from m02_runtime.contracts import SUPPORTED_LANGUAGES, Cancelled, LanguageCode, RuntimeOpenRequest
from m03_llm_gateway.api import FakeLlmGateway
from m05_query_planner.api import plan_brief
from m05_query_planner.contracts import QuerySetDraft, ResearchPromptInput
from m05_query_planner.prompts import build_brief_request
from m05_query_planner.selftest.fixtures import (
    make_brief_draft_json,
    make_valid_query_set_draft,
)


def test_standard_plan_twelve_languages_english_first(tmp_path: Path) -> None:
    draft_json = make_brief_draft_json(
        prompt_language="en",
        language_order=("ja", "de", "fr", "unknown_lang", "zh", "ru"),
        query_sets=tuple(make_valid_query_set_draft(code) for code in SUPPORTED_LANGUAGES[:16]),
    )
    llm = FakeLlmGateway(answers=(draft_json,))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(prompt_text="Hybrid retrieval", depth_profile="standard"),
            llm,
        )
    langs = tuple(item.language for item in brief.query_sets)
    assert len(langs) == 12
    assert langs[0] == "en"
    assert langs[:6] == ("en", "ja", "de", "fr", "zh", "ru")
    assert len(llm.recorded_prompts) == 1


def test_non_english_prompt_places_en_first_and_prompt_second(tmp_path: Path) -> None:
    draft_json = make_brief_draft_json(
        prompt_language="xx",
        language_order=("de", "fr", "ru", "en"),
        query_sets=tuple(
            make_valid_query_set_draft(code) for code in ("en", "ru", "de", "fr", "zh", "es")
        ),
    )
    llm = FakeLlmGateway(answers=(draft_json,))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="гибридный поиск",
                depth_profile="quick",
                search_languages=("fr", "de", "ru", "en", "zh", "es"),
            ),
            llm,
        )
    assert brief.prompt_language == "ru"
    assert tuple(item.language for item in brief.query_sets) == (
        "en",
        "ru",
        "de",
        "fr",
        "zh",
        "es",
    )


def test_extra_queries_dropped_and_duplicates_cleaned(tmp_path: Path) -> None:
    en_draft = QuerySetDraft(
        language="en",
        academic_queries=("  q1 ", "Q1", "q2", "q3", "q4"),
        book_queries=("b1", "b2", "b3", "b4"),
        web_queries=("w1", "", "w2", "w3"),
    )
    draft_json = make_brief_draft_json(
        prompt_language="en",
        language_order=("en",),
        query_sets=(en_draft,),
    )
    llm = FakeLlmGateway(answers=(draft_json,))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="Hybrid retrieval",
                depth_profile="quick",
                search_languages=("en",),
            ),
            llm,
        )
    assert brief.query_sets[0].academic_queries == ("q1", "q2", "q3")
    assert brief.query_sets[0].book_queries == ("b1", "b2", "b3")
    assert brief.query_sets[0].web_queries == ("w1", "w2", "w3")


def test_brief_hash_matches_canonical_json_excluding_hash_and_mode(tmp_path: Path) -> None:
    langs: tuple[LanguageCode, ...] = ("en", "de")
    draft_json = make_brief_draft_json(
        prompt_language="en",
        language_order=langs,
        query_sets=tuple(make_valid_query_set_draft(code) for code in langs),
    )
    request = ResearchPromptInput(
        prompt_text="Hybrid retrieval",
        depth_profile="quick",
        search_languages=langs,
    )
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(context, request, FakeLlmGateway(answers=(draft_json,)))
    dumped = brief.model_dump(mode="json")
    dumped.pop("brief_hash")
    dumped.pop("planning_mode")
    expected_hash = hashlib.sha256(
        json.dumps(dumped, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
            "utf-8"
        )
    ).hexdigest()
    assert brief.brief_hash == expected_hash


def test_cancelled_context_raises_without_fallback(tmp_path: Path) -> None:
    llm = FakeLlmGateway(answers=(), reachable=False)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        context.cancel.cancel()
        with pytest.raises(Cancelled):
            plan_brief(
                context,
                ResearchPromptInput(prompt_text="Hybrid retrieval", depth_profile="quick"),
                llm,
            )


def test_brief_system_prompt_guides_disambiguation_angles_and_core_themes() -> None:
    request = build_brief_request("Sea pineapple farming", ("en", "ja"), 2, ("en",))
    prompt = request.system_prompt.lower()
    assert "disambiguat" in prompt
    assert "scientific" in prompt
    assert "taxonomic" in prompt or "binomial" in prompt
    assert "applied" in prompt
    assert "methodological" in prompt
    assert "synonym" in prompt
    assert "handbook" in prompt
    assert "core_themes" in prompt
    assert "ranking" in prompt
    assert "writing system" in prompt
    assert "academic_queries" in prompt
    assert "book_queries" in prompt
    assert "web_queries" in prompt
