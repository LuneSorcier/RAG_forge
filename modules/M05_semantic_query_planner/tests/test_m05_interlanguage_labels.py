import json
from collections.abc import Mapping
from pathlib import Path
from typing import override

from m02_runtime.api import open_runtime
from m02_runtime.contracts import LanguageCode, RuntimeOpenRequest
from m03_llm_gateway.api import FakeLlmGateway
from m05_query_planner.api import plan_brief
from m05_query_planner.contracts import (
    InterlanguageResolver,
    QuerySetDraft,
    ResearchPromptInput,
    SemanticResearchBrief,
)
from m05_query_planner.selftest.fixtures import (
    make_brief_draft_json,
    make_repair_json,
    make_valid_query_set_draft,
)

LANGUAGES: tuple[LanguageCode, ...] = ("en", "ru", "de")


class RecordingResolver(InterlanguageResolver):
    def __init__(self, labels: Mapping[LanguageCode, str]) -> None:
        self._labels = labels
        self.calls: list[tuple[str, tuple[LanguageCode, ...]]] = []

    @override
    def resolve_labels(
        self, concept: str, languages: tuple[LanguageCode, ...]
    ) -> Mapping[LanguageCode, str]:
        self.calls.append((concept, languages))
        return self._labels


def _draft_json(anchors: tuple[str, ...], russian: QuerySetDraft | None = None) -> str:
    payload = json.loads(
        make_brief_draft_json(
            prompt_language="en",
            language_order=LANGUAGES,
            query_sets=(
                make_valid_query_set_draft("en"),
                russian or make_valid_query_set_draft("ru"),
                make_valid_query_set_draft("de"),
            ),
        )
    )
    return json.dumps(payload | {"mandatory_anchors": anchors}, ensure_ascii=False)


def _plan(
    tmp_path: Path,
    llm: FakeLlmGateway,
    resolver: InterlanguageResolver | None,
    prompt_text: str = "Sociocracy",
) -> SemanticResearchBrief:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        return plan_brief(
            context,
            ResearchPromptInput(
                prompt_text=prompt_text, depth_profile="quick", search_languages=LANGUAGES
            ),
            llm,
            interlanguage_resolver=resolver,
        )


def _queries(brief: SemanticResearchBrief, language: LanguageCode) -> tuple[str, ...]:
    found = next(item for item in brief.query_sets if item.language == language)
    return (*found.academic_queries, *found.book_queries, *found.web_queries)


def test_verified_label_replaces_core_query_when_missing(tmp_path: Path) -> None:
    resolver = RecordingResolver({"ru": "Социократия"})
    brief = _plan(
        tmp_path, FakeLlmGateway(answers=(_draft_json(("Sociocracy", "Consent")),)), resolver
    )
    assert resolver.calls == [("Sociocracy", LANGUAGES)]
    russian = next(item for item in brief.query_sets if item.language == "ru")
    original = make_valid_query_set_draft("ru")
    assert russian.academic_queries == ("Социократия", *original.academic_queries[1:])
    assert russian.book_queries == ("Социократия", *original.book_queries[1:])
    assert russian.web_queries == ("Социократия", *original.web_queries[1:])
    assert _queries(brief, "de") == (
        *make_valid_query_set_draft("de").academic_queries,
        *make_valid_query_set_draft("de").book_queries,
        *make_valid_query_set_draft("de").web_queries,
    )


def test_queries_already_using_the_verified_label_are_kept(tmp_path: Path) -> None:
    resolver = RecordingResolver({"ru": "Гибридный поиск"})
    brief = _plan(tmp_path, FakeLlmGateway(answers=(_draft_json(("Hybrid search",)),)), resolver)
    assert _queries(brief, "ru")[:3] == make_valid_query_set_draft("ru").academic_queries


def test_label_in_the_wrong_script_is_ignored(tmp_path: Path) -> None:
    resolver = RecordingResolver({"ru": "Sociocracy", "de": "社会okratia"})
    brief = _plan(tmp_path, FakeLlmGateway(answers=(_draft_json(("Sociocracy",)),)), resolver)
    assert "Sociocracy" not in _queries(brief, "ru")
    assert "社会okratia" not in _queries(brief, "de")


def test_repair_request_names_the_verified_term(tmp_path: Path) -> None:
    broken = QuerySetDraft(
        language="ru",
        academic_queries=("динkratia", "динамика", "круги"),
        book_queries=("книга", "учебник", "основы"),
        web_queries=("блог", "пример", "форум"),
    )
    llm = FakeLlmGateway(
        answers=(
            _draft_json(("Sociocracy",), broken),
            make_repair_json((make_valid_query_set_draft("ru"),)),
        )
    )
    brief = _plan(tmp_path, llm, RecordingResolver({"ru": "Социократия"}))
    assert "Социократия" in llm.recorded_prompts[1][1]
    assert _queries(brief, "ru")[0] == "Социократия"


def test_prompt_language_label_joins_the_mandatory_anchors(tmp_path: Path) -> None:
    payload = json.loads(_draft_json(("Sociocracy",))) | {"prompt_language": "ru"}
    brief = _plan(
        tmp_path,
        FakeLlmGateway(answers=(json.dumps(payload),)),
        RecordingResolver({"ru": "Социократия", "de": "Soziokratie"}),
        "Социократия в организациях",
    )
    assert brief.mandatory_anchors == ("Sociocracy", "Социократия")


def test_resolver_is_not_called_without_anchors_or_without_llm(tmp_path: Path) -> None:
    resolver = RecordingResolver({"ru": "Социократия"})
    _plan(tmp_path, FakeLlmGateway(answers=(_draft_json(()),)), resolver)
    fallback = _plan(tmp_path, FakeLlmGateway(answers=(), reachable=False), resolver)
    assert fallback.planning_mode == "deterministic_fallback"
    assert resolver.calls == []


def test_empty_resolver_answer_leaves_the_plan_unchanged_and_is_logged(tmp_path: Path) -> None:
    draft_json = _draft_json(("Sociocracy",))
    without = _plan(tmp_path, FakeLlmGateway(answers=(draft_json,)), None)
    with_empty = _plan(tmp_path, FakeLlmGateway(answers=(draft_json,)), RecordingResolver({}))
    assert with_empty == without
    entries = [
        json.loads(line)
        for log_file in (tmp_path / "app-runtime-logs").rglob("*.jsonl")
        for line in log_file.read_text(encoding="utf-8").splitlines()
    ]
    resolved = [entry for entry in entries if entry["event"] == "interlanguage_labels_resolved"]
    assert [entry["payload"]["label_count"] for entry in resolved] == [0]


def test_label_is_added_before_a_single_fallback_query(tmp_path: Path) -> None:
    prompt_text = "круговое управление в организациях"
    payload = json.loads(_draft_json(("Sociocracy",)))
    payload["prompt_language"] = "ru"
    payload["query_sets"] = [item for item in payload["query_sets"] if item["language"] != "ru"]
    brief = _plan(
        tmp_path,
        FakeLlmGateway(answers=(json.dumps(payload),)),
        RecordingResolver({"ru": "Социократия"}),
        prompt_text,
    )
    russian = next(item for item in brief.query_sets if item.language == "ru")
    assert russian.academic_queries == ("Социократия", prompt_text)
