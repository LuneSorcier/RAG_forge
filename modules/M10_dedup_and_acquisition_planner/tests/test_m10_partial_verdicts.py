import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import override

import pytest
from pydantic import BaseModel

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.contracts import (
    CompletionRequest,
    CompletionResult,
    LlmGateway,
    LlmInvalidOutput,
    LlmUnavailable,
)
from m04_embeddings.contracts import E5_DIMENSIONS, EmbeddingBatch, EmbeddingEngine, EmbeddingUsage
from m05_query_planner.contracts import SemanticResearchBrief
from m06_harvest_core.contracts import HarvestBatch
from m10_acquisition_planner.contracts import (
    AcquisitionPlan,
    AcquisitionPlanRequest,
    PlannerAdapters,
    RankingSettings,
)
from m10_acquisition_planner.planner import build_plan
from m10_acquisition_planner.selection import EMBEDDING_ONLY_RATIONALE
from m10_acquisition_planner.selftest.builders import ListLocator, candidate, scores_json
from m10_acquisition_planner.selftest.fakes import OfflineHttpClient


class FixedTitleEngine(EmbeddingEngine):
    def __init__(self, scores_by_title: Mapping[str, float]) -> None:
        self._scores = dict(scores_by_title)

    @property
    @override
    def model_id(self) -> str:
        return "fixed-title-384"

    @property
    @override
    def dimensions(self) -> int:
        return E5_DIMENSIONS

    @override
    def embed(self, texts: Sequence[str], usage: EmbeddingUsage) -> EmbeddingBatch:
        if usage == "query":
            vec = (1.0, 0.0) + (0.0,) * (E5_DIMENSIONS - 2)
            return EmbeddingBatch(
                model_id=self.model_id, dimensions=E5_DIMENSIONS, vectors=(vec,) * len(texts)
            )
        vectors: list[tuple[float, ...]] = []
        for text in texts:
            title = text.split("\n", 1)[0]
            score = self._scores.get(title, 0.0)
            orth = (max(0.0, 1.0 - score * score)) ** 0.5
            vectors.append((score, orth) + (0.0,) * (E5_DIMENSIONS - 2))
        return EmbeddingBatch(
            model_id=self.model_id, dimensions=E5_DIMENSIONS, vectors=tuple(vectors)
        )

    @override
    def count_tokens(self, text: str) -> int:
        return len(text.split())

    @override
    def relevance(self, cosine: float) -> float:
        return max(0.0, min(1.0, cosine))


class ScriptedOutcomeLlm(LlmGateway):
    def __init__(self, outcomes: Sequence[str | Exception]) -> None:
        self._outcomes = list(outcomes)
        self.call_count = 0

    @override
    def complete[T: BaseModel](
        self, request: CompletionRequest, response_model: type[T]
    ) -> CompletionResult[T]:
        _ = request
        self.call_count += 1
        if not self._outcomes:
            raise LlmUnavailable.unreachable()
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        validated = response_model.model_validate_json(outcome)
        return CompletionResult(value=validated, model="scripted-llm", attempts_used=1)

    @override
    def ping(self) -> bool:
        return True


def _sample_brief(source_budget: int = 4, reserve_budget: int = 2) -> SemanticResearchBrief:
    return SemanticResearchBrief(
        topic_slug="sociocracy-governance",
        canonical_title="Sociocracy consent governance",
        subject_domain="governance",
        prompt_language="en",
        core_themes=("sociocracy", "consent governance"),
        sub_questions=(),
        query_sets=(),
        inclusion_criteria=(),
        exclusion_criteria=(),
        source_budget=source_budget,
        reserve_budget=reserve_budget,
        brief_hash="0" * 64,
        planning_mode="llm",
    )


def _read_events(root: Path, event_name: str) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    for log_file in sorted((root / "app-runtime-logs").rglob("*.jsonl")):
        for line in log_file.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            if rec.get("event") == event_name:
                payload = rec["payload"]
                assert isinstance(payload, dict)
                found.append(payload)
    return found


def _run_partial_build(
    tmp_path: Path,
    scores_map: Mapping[str, float],
    llm: ScriptedOutcomeLlm,
    ranking: RankingSettings,
) -> AcquisitionPlan:
    candidates = tuple(
        candidate(title, f"https://example.org/{idx}", abstract_or_snippet=title)
        for idx, title in enumerate(scores_map)
    )
    adapters = PlannerAdapters(
        llm=llm,
        engine=FixedTitleEngine(scores_map),
        locator=ListLocator(lambda _doi: ()),
        http=OfflineHttpClient(),
    )
    request = AcquisitionPlanRequest(
        brief=_sample_brief(source_budget=max(len(scores_map), 1), reserve_budget=1),
        harvest_batch=HarvestBatch(
            topic_slug="sociocracy-governance", candidates=candidates, provider_statuses=()
        ),
    )
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        write_section(context, "ranking", ranking)
        return build_plan(context, request, adapters)


@pytest.mark.parametrize(
    "later_error",
    [LlmUnavailable.unreachable(), LlmInvalidOutput.after_attempts(3)],
)
def test_partial_llm_failure_retains_earlier_batches_and_applies_split_thresholds(
    tmp_path: Path, later_error: Exception
) -> None:
    scores_map = {
        "Sociocracy consent governance strong": 0.90,
        "Sociocracy consent governance mild": 0.85,
        "Unrelated hydraulics tail": 0.80,
        "Sociocracy consent governance tail keep": 0.70,
        "Sociocracy consent governance tail low": 0.45,
    }
    llm = ScriptedOutcomeLlm((scores_json((1, 0.80), (2, 0.00)), later_error))
    ranking = RankingSettings(
        llm_batch_size=2, min_semantic_score=0.35, fallback_min_semantic_score=0.50
    )
    plan = _run_partial_build(tmp_path, scores_map, llm, ranking)
    _assert_hybrid_partial_plan(plan, llm, tmp_path)


def _assert_hybrid_partial_plan(
    plan: AcquisitionPlan, llm: ScriptedOutcomeLlm, tmp_path: Path
) -> None:
    assert plan.ranking_mode == "hybrid_partial"
    assert llm.call_count == 2
    by_title = {item.title: item for item in plan.items}
    assert set(by_title) == {
        "Sociocracy consent governance strong",
        "Sociocracy consent governance mild",
        "Sociocracy consent governance tail keep",
    }
    strong = by_title["Sociocracy consent governance strong"]
    assert strong.llm_score == pytest.approx(0.80)
    assert strong.semantic_score == pytest.approx(0.85)
    mild = by_title["Sociocracy consent governance mild"]
    assert mild.llm_score == pytest.approx(0.00)
    assert mild.semantic_score == pytest.approx(0.425)
    tail = by_title["Sociocracy consent governance tail keep"]
    assert tail.llm_score is None
    assert tail.semantic_score == pytest.approx(0.70)
    assert tail.relevance_rationale == EMBEDDING_ONLY_RATIONALE
    partial_events = _read_events(tmp_path, "llm_ranking_partial")
    assert len(partial_events) == 1
    assert partial_events[0]["retained_count"] == 2
    assert partial_events[0]["unscored_count"] == 3


def test_partial_llm_where_only_unscored_tail_survives_uses_embedding_only(
    tmp_path: Path,
) -> None:
    scores_map = {
        "Sociocracy consent governance bad": 0.90,
        "Sociocracy consent governance survivor": 0.75,
    }
    llm = ScriptedOutcomeLlm((scores_json((1, 0.0)), LlmUnavailable.unreachable()))
    ranking = RankingSettings(
        llm_batch_size=1, min_semantic_score=0.60, fallback_min_semantic_score=0.50
    )
    plan = _run_partial_build(tmp_path, scores_map, llm, ranking)
    assert plan.ranking_mode == "embedding_only"
    assert [item.title for item in plan.items] == ["Sociocracy consent governance survivor"]
    assert plan.items[0].llm_score is None


@pytest.mark.parametrize(
    "first_error",
    [LlmUnavailable.unreachable(), LlmInvalidOutput.after_attempts(3)],
)
def test_zero_batch_llm_failure_falls_back_to_embedding_only(
    tmp_path: Path, first_error: Exception
) -> None:
    scores_map = {
        "Sociocracy consent governance alpha": 0.80,
        "Sociocracy consent governance beta": 0.65,
        "Sociocracy consent governance low": 0.45,
    }
    llm = ScriptedOutcomeLlm((first_error, scores_json((1, 0.95))))
    ranking = RankingSettings(
        llm_batch_size=2, min_semantic_score=0.35, fallback_min_semantic_score=0.50
    )
    plan = _run_partial_build(tmp_path, scores_map, llm, ranking)
    assert plan.ranking_mode == "embedding_only"
    assert llm.call_count == 1
    assert [item.title for item in plan.items] == [
        "Sociocracy consent governance alpha",
        "Sociocracy consent governance beta",
    ]
    assert all(item.llm_score is None for item in plan.items)
    unavailable = _read_events(tmp_path, "llm_ranking_unavailable")
    assert len(unavailable) == 1
    assert unavailable[0]["retained_count"] == 0
    assert unavailable[0]["unscored_count"] == 3
    assert _read_events(tmp_path, "llm_ranking_partial") == []
