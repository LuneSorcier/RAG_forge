from pathlib import Path

import pytest

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m10_acquisition_planner.api import apply_operator_selection, plan_from_json, plan_to_json
from m10_acquisition_planner.contracts import RankingSettings
from m10_acquisition_planner.selftest.checks import run_planner
from m10_acquisition_planner.selftest.dataset import MAIN_SCORES, OFF_TOPIC_TITLE
from m10_acquisition_planner.selftest.fakes import TitleScoringLlm
from m10_acquisition_planner.selftest.recordings import (
    language_recordings,
    language_scores,
    main_recordings,
)


def test_plan_counts_roles_and_ranks(tmp_path: Path) -> None:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        plan = run_planner(context, main_recordings(), TitleScoringLlm(MAIN_SCORES)).plan
    assert plan.ranking_mode == "embedding_plus_llm"
    assert plan.deduplicated_removed_count == 6
    assert tuple(item.rank for item in plan.items) == tuple(range(1, 23))
    assert [item.role for item in plan.items].count("primary") == 15
    assert all(0.0 <= item.semantic_score <= 1.0 for item in plan.items)
    assert OFF_TOPIC_TITLE not in {item.title for item in plan.items}
    assert plan.canonical_title
    assert plan.core_themes


def test_llm_prompt_fences_untrusted_text(tmp_path: Path) -> None:
    llm = TitleScoringLlm(MAIN_SCORES)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        run_planner(context, main_recordings(), llm)
    prompts = llm.recorded_prompts
    assert len(prompts) == 2
    assert "data" in prompts[0].system_prompt
    assert prompts[0].user_prompt.count("<untrusted_source_text>") == 20


def test_embedding_only_when_llm_unreachable(tmp_path: Path) -> None:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        plan = run_planner(
            context, main_recordings(), TitleScoringLlm(MAIN_SCORES, reachable=False)
        ).plan
    assert plan.ranking_mode == "embedding_only"
    assert all(item.llm_score is None for item in plan.items)


def test_language_cap_limits_english_primaries(tmp_path: Path) -> None:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        plan = run_planner(context, language_recordings(), TitleScoringLlm(language_scores())).plan
    primaries = [item for item in plan.items if item.role == "primary"]
    assert sum(1 for item in primaries if item.language == "en") == 8
    assert sum(1 for item in primaries if item.language == "ja") == 7
    reserves = [item for item in plan.items if item.role == "reserve"]
    assert len(reserves) == 7


def test_min_score_setting_is_respected(tmp_path: Path) -> None:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        write_section(context, "ranking", RankingSettings(min_semantic_score=0.99))
        plan = run_planner(context, main_recordings(), TitleScoringLlm(MAIN_SCORES)).plan
    assert plan.items == ()


def test_operator_selection_round_trip(tmp_path: Path) -> None:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        plan = run_planner(context, main_recordings(), TitleScoringLlm(MAIN_SCORES)).plan
    chosen = (plan.items[0].canonical_id,)
    reopened = plan_from_json(plan_to_json(apply_operator_selection(plan, chosen)))
    assert reopened == apply_operator_selection(plan, chosen)
    assert [item.included for item in reopened.items].count(True) == 1


def test_ranking_settings_reject_bool() -> None:
    with pytest.raises(ValueError, match="number"):
        RankingSettings.model_validate({"llm_batch_size": True})
