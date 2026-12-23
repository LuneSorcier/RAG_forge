import json
from pathlib import Path

import pytest

from m02_runtime.api import open_runtime
from m02_runtime.contracts import LanguageCode, RuntimeOpenRequest
from m03_llm_gateway.api import FakeLlmGateway
from m05_query_planner.api import plan_brief
from m05_query_planner.contracts import QuerySetDraft, ResearchPromptInput, SemanticResearchBrief
from m05_query_planner.selftest.fixtures import (
    make_brief_draft_json,
    make_repair_json,
    make_valid_query_set_draft,
)


def _draft_with(language: LanguageCode, query: str) -> QuerySetDraft:
    valid = make_valid_query_set_draft(language)
    return valid.model_copy(update={"book_queries": (query, *valid.book_queries[1:])})


def _plan(
    tmp_path: Path, language: LanguageCode, query: str, repair: tuple[QuerySetDraft, ...] = ()
) -> tuple[SemanticResearchBrief, FakeLlmGateway]:
    companion: LanguageCode = "de" if language == "en" else "en"
    languages: tuple[LanguageCode, ...] = (companion, language)
    draft_json = make_brief_draft_json(
        prompt_language=companion,
        language_order=languages,
        query_sets=(make_valid_query_set_draft(companion), _draft_with(language, query)),
    )
    answers = (draft_json, make_repair_json(repair)) if repair else (draft_json,)
    llm = FakeLlmGateway(answers=answers)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        brief = plan_brief(
            context,
            ResearchPromptInput(
                prompt_text="Sociocracy", depth_profile="quick", search_languages=languages
            ),
            llm,
        )
    return brief, llm


def _events(tmp_path: Path) -> list[dict[str, object]]:
    return [
        json.loads(line)
        for log_file in sorted((tmp_path / "app-runtime-logs").rglob("*.jsonl"))
        for line in log_file.read_text(encoding="utf-8").splitlines()
    ]


@pytest.mark.parametrize(
    ("language", "query"),
    [
        ("zh", "社会okratia 组织治理"),
        ("ja", "ソシオkratie 組織"),
        ("ko", "소시오kratie 조직"),
        ("el", "κοινωνιοκρατία الحوكمة"),
        ("el", "κοινωνιοالحوكمة"),
        ("ru", "динkratia управление"),
        ("ar", "الحوكمة динамика"),
        ("hi", "समाजkratie शासन"),
        ("zh", "社会治理 ソシオクラシー"),
        ("ta", "தேடல் సామాజిక"),
        ("en", "socioлизм handbook"),
        ("pt", "governança 社会 dinâmica"),
    ],
)
def test_corrupted_script_query_set_is_rejected(
    tmp_path: Path, language: LanguageCode, query: str
) -> None:
    brief, llm = _plan(tmp_path, language, query)
    assert language not in tuple(item.language for item in brief.query_sets)
    assert len(llm.recorded_prompts) == 2


@pytest.mark.parametrize(
    ("language", "query"),
    [
        ("zh", "RAG技术 手册"),
        ("zh", "Many Voices One Song Ted Rau"),
        ("ja", "Webアプリ 設計"),
        ("ja", "eラーニング 入門"),
        ("ko", "AI를 이용한 검색"),
        ("ko", "사회 社會 거버넌스"),
        ("ru", "RAG-система внедрение"),
        ("el", "δυναμική διακυβέρνηση Sociocracy"),
        ("ur", "ہائبرڈ تلاش search"),
        ("en", "TGFβ and β-carotene review"),
        ("yo", "àwárí àpapọ̀ ìwé"),
        ("uz", "o\u02bbzbek qidiruv"),
    ],
)
def test_legitimate_script_combinations_stay_accepted(
    tmp_path: Path, language: LanguageCode, query: str
) -> None:
    brief, llm = _plan(tmp_path, language, query)
    assert language in tuple(item.language for item in brief.query_sets)
    assert len(llm.recorded_prompts) == 1


def test_mixed_script_query_set_is_repaired_with_the_offending_word(tmp_path: Path) -> None:
    brief, llm = _plan(
        tmp_path, "zh", "社会okratia 组织治理", repair=(make_valid_query_set_draft("zh"),)
    )
    assert tuple(item.language for item in brief.query_sets) == ("en", "zh")
    assert "社会okratia" in llm.recorded_prompts[1][1]
    assert "社会okratia" not in brief.model_dump_json()
    rejected = [entry for entry in _events(tmp_path) if entry["event"] == "query_set_rejected"]
    assert len(rejected) == 1
    assert rejected[0]["level"] == "WARNING"
    assert "mixed_script" in str(rejected[0]["payload"])
