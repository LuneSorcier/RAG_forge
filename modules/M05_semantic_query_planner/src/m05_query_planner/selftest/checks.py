import json
from collections.abc import Callable

from pydantic import BaseModel, Field

from m02_runtime.api import RuntimeContext, char_script
from m02_runtime.contracts import SUPPORTED_LANGUAGES, ConfigInvalid, LanguageCode
from m03_llm_gateway.api import FakeLlmGateway
from m05_query_planner.contracts import EMPTY_PROMPT_MESSAGE, EmptyPrompt, ResearchPromptInput
from m05_query_planner.planner import plan_brief
from m05_query_planner.selftest.fixtures import (
    make_brief_draft_json,
    make_invalid_latin_japanese_draft,
    make_repair_json,
    make_valid_query_set_draft,
)

QUICK_BUDGET_SENTENCE: str = "Quick plans 15 sources plus 7 reserves"
STANDARD_LANGUAGES_SENTENCE: str = (
    "A Standard plan for an English prompt searches in 12 languages, English first"
)
QUERY_SHAPE_SENTENCE: str = (
    "Every chosen language has exactly 3 academic, 3 book and 3 web searches, "
    "none empty, no duplicates"
)
JAPANESE_REPAIR_SENTENCE: str = (
    "An AI answer whose Japanese searches contain no Japanese characters is repaired "
    "by asking once more"
)
DROPPED_LANGUAGE_SENTENCE: str = (
    "A language whose searches are still wrong after the repair is dropped and logged, "
    "and the plan goes on"
)
RUSSIAN_FALLBACK_SENTENCE: str = (
    "With the AI switched off, a prompt in Russian gets a basic plan with Russian searches, "
    "labelled as a fallback plan"
)
FINGERPRINT_SENTENCE: str = (
    "The same prompt and the same AI answers give the same plan fingerprint twice"
)
EMPTY_PROMPT_SENTENCE: str = 'An empty prompt is refused with "Please type a research topic"'
QUICK_LANGS_WITH_JA: tuple[LanguageCode, ...] = ("en", "ja", "de", "fr", "es", "zh")
HEX_SHA256_LENGTH: int = 64


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Check text without the [PASS] prefix, in golden order")
    passed: bool = Field(description="True when the observed behaviour matched the expectation")
    expected: str | None = Field(default=None, description="What a passing run shows")
    actual: str | None = Field(default=None, description="What this run showed")


def guarded_check(sentence: str, probe: Callable[[], SelfTestCheck]) -> SelfTestCheck:
    try:
        return probe()
    except (OSError, ValueError, RuntimeError, ConfigInvalid, EmptyPrompt) as err:
        return SelfTestCheck(
            sentence=sentence,
            passed=False,
            expected="the check runs to the end",
            actual=f"{type(err).__name__}: {err}",
        )


def check_quick_budgets(context: RuntimeContext) -> SelfTestCheck:
    llm = FakeLlmGateway(answers=(), reachable=False)
    brief = plan_brief(
        context,
        ResearchPromptInput(prompt_text="Offline hybrid retrieval", depth_profile="quick"),
        llm,
    )
    passed = brief.source_budget == 15 and brief.reserve_budget == 7
    return SelfTestCheck(
        sentence=QUICK_BUDGET_SENTENCE,
        passed=passed,
        expected="source_budget=15, reserve_budget=7",
        actual=f"source_budget={brief.source_budget}, reserve_budget={brief.reserve_budget}",
    )


def check_standard_twelve_languages(context: RuntimeContext) -> SelfTestCheck:
    draft_json = make_brief_draft_json(
        prompt_language="en",
        language_order=("ja", "de", "fr", "zh", "ru", "es", "pt", "hi", "ar", "ko", "it", "en"),
        query_sets=tuple(make_valid_query_set_draft(code) for code in SUPPORTED_LANGUAGES[:16]),
    )
    llm = FakeLlmGateway(answers=(draft_json,))
    brief = plan_brief(
        context,
        ResearchPromptInput(prompt_text="Hybrid retrieval systems", depth_profile="standard"),
        llm,
    )
    languages = tuple(item.language for item in brief.query_sets)
    passed = len(languages) == 12 and languages[0] == "en"
    return SelfTestCheck(
        sentence=STANDARD_LANGUAGES_SENTENCE,
        passed=passed,
        expected="12 languages with 'en' first",
        actual=f"count={len(languages)}, first={languages[0] if languages else None}",
    )


def check_query_shapes_and_uniqueness(context: RuntimeContext) -> SelfTestCheck:
    draft_json = make_brief_draft_json(
        prompt_language="en",
        language_order=SUPPORTED_LANGUAGES[:12],
        query_sets=tuple(make_valid_query_set_draft(code) for code in SUPPORTED_LANGUAGES[:12]),
    )
    llm = FakeLlmGateway(answers=(draft_json,))
    brief = plan_brief(
        context,
        ResearchPromptInput(prompt_text="Hybrid retrieval systems", depth_profile="standard"),
        llm,
    )
    all_valid = bool(brief.query_sets)
    for item in brief.query_sets:
        for group in (item.academic_queries, item.book_queries, item.web_queries):
            cleaned = [query.strip() for query in group if query.strip()]
            distinct = {query.casefold() for query in cleaned}
            if len(group) != 3 or len(cleaned) != 3 or len(distinct) != 3:
                all_valid = False
    return SelfTestCheck(
        sentence=QUERY_SHAPE_SENTENCE,
        passed=all_valid,
        expected="3 non-empty unique queries per category for every language",
        actual=f"all_valid={all_valid}, languages={len(brief.query_sets)}",
    )


def check_japanese_repair(context: RuntimeContext) -> SelfTestCheck:
    first_sets = tuple(
        make_invalid_latin_japanese_draft() if code == "ja" else make_valid_query_set_draft(code)
        for code in QUICK_LANGS_WITH_JA
    )
    draft_json = make_brief_draft_json(
        prompt_language="en",
        language_order=QUICK_LANGS_WITH_JA,
        query_sets=first_sets,
    )
    repair_json = make_repair_json((make_valid_query_set_draft("ja"),))
    llm = FakeLlmGateway(answers=(draft_json, repair_json))
    brief = plan_brief(
        context,
        ResearchPromptInput(
            prompt_text="Hybrid retrieval systems",
            depth_profile="quick",
            search_languages=QUICK_LANGS_WITH_JA,
        ),
        llm,
    )
    ja_set = next((item for item in brief.query_sets if item.language == "ja"), None)
    has_ja_script = ja_set is not None and any(
        char_script(char) in {"kana", "han"}
        for query in (ja_set.academic_queries + ja_set.book_queries + ja_set.web_queries)
        for char in query
    )
    passed = len(llm.recorded_prompts) == 2 and has_ja_script and len(brief.query_sets) == 6
    return SelfTestCheck(
        sentence=JAPANESE_REPAIR_SENTENCE,
        passed=passed,
        expected="2 LLM calls and 'ja' repaired with Japanese script",
        actual=f"calls={len(llm.recorded_prompts)}, has_ja_script={has_ja_script}",
    )


def _has_dropped_japanese_log(context: RuntimeContext) -> bool:
    log_files = sorted(context.paths.app_runtime_logs_dir.rglob("*.jsonl"))
    for log_file in log_files:
        for line in log_file.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            if (
                record.get("module_id") == "M05"
                and record.get("event") == "language_dropped"
                and record.get("payload", {}).get("language") == "ja"
            ):
                return True
    return False


def check_unrepaired_language_dropped(context: RuntimeContext) -> SelfTestCheck:
    first_sets = tuple(
        make_invalid_latin_japanese_draft() if code == "ja" else make_valid_query_set_draft(code)
        for code in QUICK_LANGS_WITH_JA
    )
    draft_json = make_brief_draft_json(
        prompt_language="en",
        language_order=QUICK_LANGS_WITH_JA,
        query_sets=first_sets,
    )
    repair_json = make_repair_json((make_invalid_latin_japanese_draft(),))
    llm = FakeLlmGateway(answers=(draft_json, repair_json))
    brief = plan_brief(
        context,
        ResearchPromptInput(
            prompt_text="Hybrid retrieval systems",
            depth_profile="quick",
            search_languages=QUICK_LANGS_WITH_JA,
        ),
        llm,
    )
    languages = tuple(item.language for item in brief.query_sets)
    logged = _has_dropped_japanese_log(context)
    passed = (
        len(llm.recorded_prompts) == 2 and "ja" not in languages and len(languages) == 5 and logged
    )
    return SelfTestCheck(
        sentence=DROPPED_LANGUAGE_SENTENCE,
        passed=passed,
        expected="2 LLM calls, 'ja' dropped, 5 kept, language_dropped logged",
        actual=f"calls={len(llm.recorded_prompts)}, languages={languages}, logged={logged}",
    )


def check_russian_fallback(context: RuntimeContext) -> SelfTestCheck:
    llm = FakeLlmGateway(answers=(), reachable=False)
    brief = plan_brief(
        context,
        ResearchPromptInput(prompt_text="гибридный поиск документов", depth_profile="quick"),
        llm,
    )
    passed = (
        brief.planning_mode == "deterministic_fallback"
        and brief.prompt_language == "ru"
        and len(brief.query_sets) == 1
        and brief.query_sets[0].language == "ru"
        and brief.query_sets[0].academic_queries == ("гибридный поиск документов",)
    )
    return SelfTestCheck(
        sentence=RUSSIAN_FALLBACK_SENTENCE,
        passed=passed,
        expected="deterministic_fallback, prompt_language='ru', 1 Russian query set",
        actual=(
            f"mode={brief.planning_mode}, lang={brief.prompt_language}, "
            f"sets={len(brief.query_sets)}"
        ),
    )


def check_deterministic_fingerprint(context: RuntimeContext) -> SelfTestCheck:
    draft_json = make_brief_draft_json(
        prompt_language="en",
        language_order=QUICK_LANGS_WITH_JA,
        query_sets=tuple(make_valid_query_set_draft(code) for code in QUICK_LANGS_WITH_JA),
    )
    request = ResearchPromptInput(
        prompt_text="Hybrid retrieval systems",
        depth_profile="quick",
        search_languages=QUICK_LANGS_WITH_JA,
    )
    first = plan_brief(context, request, FakeLlmGateway(answers=(draft_json,)))
    second = plan_brief(context, request, FakeLlmGateway(answers=(draft_json,)))
    passed = len(first.brief_hash) == HEX_SHA256_LENGTH and first.brief_hash == second.brief_hash
    return SelfTestCheck(
        sentence=FINGERPRINT_SENTENCE,
        passed=passed,
        expected="identical 64-char SHA-256 brief_hash",
        actual=f"first={first.brief_hash[:12]}, second={second.brief_hash[:12]}",
    )


def check_empty_prompt_refused(context: RuntimeContext) -> SelfTestCheck:
    llm = FakeLlmGateway(answers=(), reachable=False)
    actual_message = "no error raised"
    try:
        plan_brief(
            context,
            ResearchPromptInput(prompt_text="   \t\n ", depth_profile="quick"),
            llm,
        )
    except EmptyPrompt as err:
        actual_message = str(err)
    passed = actual_message == EMPTY_PROMPT_MESSAGE and not llm.recorded_prompts
    return SelfTestCheck(
        sentence=EMPTY_PROMPT_SENTENCE,
        passed=passed,
        expected=EMPTY_PROMPT_MESSAGE,
        actual=actual_message,
    )
