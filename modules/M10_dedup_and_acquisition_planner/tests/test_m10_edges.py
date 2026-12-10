import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest
from pydantic import BaseModel

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import Cancelled, RuntimeOpenRequest
from m03_llm_gateway.contracts import CompletionRequest, CompletionResult, LlmGateway
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
)
from m10_acquisition_planner.contracts import RankingSettings, ScoreBatch
from m10_acquisition_planner.selftest.builders import (
    ListLocator,
    candidate,
    plan_for,
    scores_json,
)


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def two_candidates() -> tuple[DiscoveredCandidate, ...]:
    return (
        candidate("Hybrid retrieval one", "https://a.org/1"),
        candidate("Hybrid retrieval two", "https://a.org/2"),
    )


def test_cancel_during_enrichment(context: RuntimeContext) -> None:
    def cancel_now(doi: str) -> tuple[str, ...]:
        _ = doi
        context.cancel.cancel()
        return ()

    locator = ListLocator(cancel_now)
    items = (candidate("A", "", doi="10.1/a"), candidate("B", "", doi="10.1/b"))
    with pytest.raises(Cancelled):
        plan_for(context, items, locator=locator)
    assert len(locator.calls) == 1


class CancellingLlm(LlmGateway):
    def __init__(self, context: RuntimeContext) -> None:
        self._context = context
        self.calls = 0

    @override
    def complete[T: BaseModel](
        self, request: CompletionRequest, response_model: type[T]
    ) -> CompletionResult[T]:
        _ = request
        self.calls += 1
        self._context.cancel.cancel()
        value = response_model.model_validate(
            ScoreBatch.model_validate_json(scores_json((1, 1.0))).model_dump()
        )
        return CompletionResult(value=value, model="fake", attempts_used=1)

    @override
    def ping(self) -> bool:
        return True


def test_cancel_during_llm_batching(context: RuntimeContext) -> None:
    write_section(context, "ranking", RankingSettings(llm_batch_size=1, min_semantic_score=0.0))
    llm = CancellingLlm(context)
    with pytest.raises(Cancelled):
        plan_for(context, two_candidates(), llm)
    assert llm.calls == 1


def test_language_cap_falls_back_and_ignores_unknown(context: RuntimeContext) -> None:
    write_section(
        context, "ranking", RankingSettings(min_semantic_score=0.0, max_language_share=0.14)
    )
    english = tuple(
        candidate(f"Hybrid retrieval {n}", f"https://a.org/{n}", language="en") for n in range(4)
    )
    items = (*english, candidate("Hybrid retrieval none", "https://a.org/none", language=None))
    plan = plan_for(context, items)
    assert len(plan.items) == 5
    assert {item.role for item in plan.items} == {"primary"}


def test_example_config_ranking_section_loads(tmp_path: Path) -> None:
    example = Path(__file__).resolve().parents[3] / "config" / "runtime_config.example.yaml"
    (tmp_path / "config").mkdir()
    shutil.copyfile(example, tmp_path / "config" / "runtime_config.yaml")
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        assert opened.section("ranking", RankingSettings) == RankingSettings()
