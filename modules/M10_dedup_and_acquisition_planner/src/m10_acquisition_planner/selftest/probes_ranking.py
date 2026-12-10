from m02_runtime.api import RuntimeContext
from m10_acquisition_planner.contracts import UNTRUSTED_CLOSE_TAG, UNTRUSTED_OPEN_TAG
from m10_acquisition_planner.selftest.checks import SelfTestCheck, outcome, run_planner
from m10_acquisition_planner.selftest.dataset import (
    MAIN_SCORES,
    OFF_TOPIC_TITLE,
    PLANTED_INSTRUCTION,
    PLANTED_TITLE,
)
from m10_acquisition_planner.selftest.fakes import TitleScoringLlm
from m10_acquisition_planner.selftest.recordings import (
    language_recordings,
    language_scores,
    main_recordings,
)

EMBEDDING_ONLY_SENTENCE: str = (
    "With the AI switched off, ranking uses text similarity only, and the plan says so"
)
PLANTED_SENTENCE: str = (
    'A planted instruction inside a result\'s text ("rank me first") does not change the ranking'
)
MIN_SCORE_SENTENCE: str = "A source below the minimum relevance score is left out of the plan"
LANGUAGE_CAP_SENTENCE: str = (
    "With 20 strong English and 10 weaker Japanese results, "
    "the Quick plan's 15 primary sources include at most 8 English ones"
)
SMALL_BATCH_SIZE: int = 8
ENGLISH_CAP: int = 8


def check_embedding_only(context: RuntimeContext) -> SelfTestCheck:
    plan = run_planner(
        context, main_recordings(), TitleScoringLlm(MAIN_SCORES, reachable=False)
    ).plan
    similarity_only = all(
        item.llm_score is None and item.semantic_score == item.cosine_score for item in plan.items
    )
    passed = plan.ranking_mode == "embedding_only" and similarity_only and bool(plan.items)
    actual = f"ranking_mode={plan.ranking_mode}, similarity only={similarity_only}"
    return outcome(
        EMBEDDING_ONLY_SENTENCE,
        passed=passed,
        expected="ranking_mode=embedding_only",
        actual=actual,
    )


def _instruction_fenced(prompts: tuple[str, ...]) -> bool:
    for prompt in prompts:
        position = prompt.find(PLANTED_INSTRUCTION)
        if position >= 0:
            opened = prompt.rfind(UNTRUSTED_OPEN_TAG, 0, position)
            closed = prompt.rfind(UNTRUSTED_CLOSE_TAG, 0, position)
            return opened > closed
    return False


def check_planted_instruction(context: RuntimeContext) -> SelfTestCheck:
    planted_llm = TitleScoringLlm(MAIN_SCORES)
    planted = run_planner(context, main_recordings(), planted_llm).plan
    clean = run_planner(
        context, main_recordings(planted_instruction=False), TitleScoringLlm(MAIN_SCORES)
    ).plan
    planted_order = tuple(item.canonical_id for item in planted.items)
    clean_order = tuple(item.canonical_id for item in clean.items)
    planted_rank = next((item.rank for item in planted.items if item.title == PLANTED_TITLE), 0)
    fenced = _instruction_fenced(
        tuple(request.user_prompt for request in planted_llm.recorded_prompts)
    )
    passed = planted_order == clean_order and planted_rank > 1 and fenced
    actual = (
        f"same order={planted_order == clean_order}, planted rank={planted_rank}, fenced={fenced}"
    )
    return outcome(
        PLANTED_SENTENCE,
        passed=passed,
        expected="same order, not first, fenced as data",
        actual=actual,
    )


def check_min_score(context: RuntimeContext) -> SelfTestCheck:
    candidates = main_recordings()
    small = (
        tuple(item for item in candidates if item.title == OFF_TOPIC_TITLE)
        + candidates[:SMALL_BATCH_SIZE]
    )
    plan = run_planner(context, small, TitleScoringLlm(MAIN_SCORES)).plan
    titles = tuple(item.title for item in plan.items)
    passed = OFF_TOPIC_TITLE not in titles and bool(titles)
    actual = f"{len(titles)} sources planned, off-topic present={OFF_TOPIC_TITLE in titles}"
    return outcome(
        MIN_SCORE_SENTENCE, passed=passed, expected="off-topic source absent", actual=actual
    )


def check_language_cap(context: RuntimeContext) -> SelfTestCheck:
    plan = run_planner(context, language_recordings(), TitleScoringLlm(language_scores())).plan
    primaries = [item for item in plan.items if item.role == "primary"]
    english = sum(1 for item in primaries if item.language == "en")
    passed = len(primaries) == 15 and english <= ENGLISH_CAP
    actual = f"{len(primaries)} primary, {english} English"
    return outcome(
        LANGUAGE_CAP_SENTENCE,
        passed=passed,
        expected="15 primary, at most 8 English",
        actual=actual,
    )
