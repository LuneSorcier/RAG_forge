from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import override

from pydantic import BaseModel

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.contracts import (
    CompletionRequest,
    CompletionResult,
    LlmGateway,
    LlmUnavailable,
)
from m04_embeddings.contracts import E5_DIMENSIONS, EmbeddingBatch, EmbeddingEngine, EmbeddingUsage
from m05_query_planner.contracts import SemanticResearchBrief
from m06_harvest_core.contracts import HarvestBatch, OpenAccessLocator, PoliteHttpClient
from m10_acquisition_planner.contracts import (
    AcquisitionPlanRequest,
    PlannerAdapters,
    RankingSettings,
)
from m10_acquisition_planner.merging import deduplicate
from m10_acquisition_planner.planner import build_plan
from m10_acquisition_planner.scoring import (
    CosineScored,
    LlmBatchScorer,
    batch_request_cache_key,
    score_with_llm,
)
from m10_acquisition_planner.selftest.builders import candidate, scores_json
from m10_acquisition_planner.selftest.fakes import OfflineHttpClient

SHA256_HEX_LEN = 64


class FlatEmbeddingEngine(EmbeddingEngine):
    @property
    @override
    def model_id(self) -> str:
        return "flat-384"

    @property
    @override
    def dimensions(self) -> int:
        return E5_DIMENSIONS

    @override
    def embed(self, texts: Sequence[str], usage: EmbeddingUsage) -> EmbeddingBatch:
        _ = usage
        vec = (1.0, 0.0) + (0.0,) * (E5_DIMENSIONS - 2)
        return EmbeddingBatch(
            model_id=self.model_id, dimensions=E5_DIMENSIONS, vectors=(vec,) * len(texts)
        )

    @override
    def count_tokens(self, text: str) -> int:
        return len(text.split())

    @override
    def relevance(self, cosine: float) -> float:
        return max(0.0, min(1.0, cosine))


class OrderTrackingLlm(LlmGateway):
    def __init__(self, scores_by_title: Mapping[str, float], events: list[str]) -> None:
        self._scores = dict(scores_by_title)
        self._events = events

    @override
    def complete[T: BaseModel](
        self, request: CompletionRequest, response_model: type[T]
    ) -> CompletionResult[T]:
        self._events.append("llm")
        scores: list[dict[str, object]] = []
        number = 0
        for line in request.user_prompt.splitlines():
            if line.startswith("Title: "):
                number += 1
                title = line.removeprefix("Title: ")
                scores.append(
                    {"number": number, "score": self._scores.get(title, 0.0), "rationale": "ok"}
                )
        value = response_model.model_validate({"scores": scores})
        return CompletionResult(value=value, model="order-llm", attempts_used=1)

    @override
    def ping(self) -> bool:
        return True


class OrderTrackingLocator(OpenAccessLocator):
    def __init__(self, events: list[str]) -> None:
        self._events = events
        self.calls: list[str] = []

    @override
    def locate(self, doi: str, http: PoliteHttpClient) -> tuple[str, ...]:
        _ = http
        self._events.append(f"locate:{doi}")
        self.calls.append(doi)
        return (f"https://oa.example.org/{doi}.pdf",)


class SequenceLlm(LlmGateway):
    def __init__(self, outcomes: Sequence[str | Exception]) -> None:
        self._outcomes = list(outcomes)
        self.calls = 0

    @override
    def complete[T: BaseModel](
        self, request: CompletionRequest, response_model: type[T]
    ) -> CompletionResult[T]:
        _ = request
        self.calls += 1
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return CompletionResult(
            value=response_model.model_validate_json(outcome),
            model="seq-llm",
            attempts_used=1,
        )

    @override
    def ping(self) -> bool:
        return True


def _brief(source_budget: int = 2, reserve_budget: int = 1) -> SemanticResearchBrief:
    return SemanticResearchBrief(
        topic_slug="sociocracy",
        canonical_title="Sociocracy governance",
        subject_domain="governance",
        prompt_language="en",
        core_themes=("sociocracy",),
        sub_questions=(),
        query_sets=(),
        inclusion_criteria=(),
        exclusion_criteria=(),
        source_budget=source_budget,
        reserve_budget=reserve_budget,
        brief_hash="0" * 64,
        planning_mode="llm",
    )


def test_enrichment_runs_after_llm_ranking_and_only_on_kept_slots(tmp_path: Path) -> None:
    events: list[str] = []
    titles = (
        ("Keep Primary 1", "10.1000/p1", 0.95),
        ("Keep Primary 2", "10.1000/p2", 0.90),
        ("Keep Reserve 1", "10.1000/r1", 0.85),
        ("Dropped By Budget", "10.1000/drop-budget", 0.70),
        ("Dropped By Score", "10.1000/drop-score", 0.05),
    )
    candidates = tuple(
        candidate(title, f"https://pub.example.org/{idx}", doi=doi)
        for idx, (title, doi, _score) in enumerate(titles)
    )
    llm = OrderTrackingLlm({title: score for title, _doi, score in titles}, events)
    locator = OrderTrackingLocator(events)
    adapters = PlannerAdapters(
        llm=llm,
        engine=FlatEmbeddingEngine(),
        locator=locator,
        http=OfflineHttpClient(),
    )
    request = AcquisitionPlanRequest(
        brief=_brief(source_budget=2, reserve_budget=1),
        harvest_batch=HarvestBatch(
            topic_slug="sociocracy", candidates=candidates, provider_statuses=()
        ),
    )
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        write_section(
            context,
            "ranking",
            RankingSettings(shortlist_factor=3, llm_batch_size=10, min_semantic_score=0.60),
        )
        plan = build_plan(context, request, adapters)

    assert len(plan.items) == 3
    assert events[0] == "llm"
    assert locator.calls == ["10.1000/p1", "10.1000/p2", "10.1000/r1"]
    assert all(item.download_links for item in plan.items)


def test_batch_request_cache_key_normalizes_whitespace_and_uses_sha256() -> None:
    first = CompletionRequest(
        system_prompt="Rate   sources.\r\nBe fair. ",
        user_prompt="Topic:  Sociocracy\r\nTitle: Many Voices   One Song\n",
    )
    second = CompletionRequest(
        system_prompt="Rate sources.\nBe fair.",
        user_prompt="Topic: Sociocracy\nTitle: Many Voices One Song",
    )
    different = CompletionRequest(
        system_prompt="Rate sources.\nBe fair.",
        user_prompt="Topic: Sociocracy\nTitle: We the People",
    )
    key_first = batch_request_cache_key(first)
    assert len(key_first) == SHA256_HEX_LEN
    assert key_first == batch_request_cache_key(second)
    assert key_first != batch_request_cache_key(different)


def test_score_with_llm_caches_identical_batches_in_memory(tmp_path: Path) -> None:
    sources = deduplicate(
        (
            candidate(
                "Sociocracy guide",
                "https://mirror-a.example.org/doc",
                abstract_or_snippet="Consent  governance\r\nmanual.",
            ),
            candidate(
                "Sociocracy guide",
                "https://mirror-b.example.org/doc",
                abstract_or_snippet="Consent governance\nmanual.",
            ),
        )
    )
    shortlist = tuple(CosineScored(source=src, cosine_score=0.8) for src in sources)
    llm = SequenceLlm((scores_json((1, 0.92)),))
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        verdicts = score_with_llm(context, llm, ("Sociocracy", ("consent",)), shortlist, 1)
    assert llm.calls == 1
    assert verdicts is not None
    assert [entry.score if entry is not None else None for entry in verdicts] == [0.92, 0.92]
    logs = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (tmp_path / "app-runtime-logs").rglob("*.jsonl")
    )
    assert "llm_ranking_batch_cache_hit" in logs


def test_batch_scorer_caches_only_successes_and_never_failures(tmp_path: Path) -> None:
    sources = deduplicate(
        (
            candidate("Batch one source", "https://a.example.org/1"),
            candidate("Batch two source", "https://a.example.org/2"),
        )
    )
    shortlist = tuple(CosineScored(source=src, cosine_score=0.8) for src in sources)
    llm = SequenceLlm(
        (
            scores_json((1, 0.88)),
            LlmUnavailable.unreachable(),
            scores_json((1, 0.77)),
        )
    )
    scorer = LlmBatchScorer(llm)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        first_run = scorer.score(context, ("Sociocracy", ("consent",)), shortlist, 1)
        assert first_run is not None
        assert first_run[0] is not None
        assert first_run[0].score == 0.88
        assert first_run[1] is None
        assert scorer.cached_batch_count == 1
        assert llm.calls == 2

        second_run = scorer.score(context, ("Sociocracy", ("consent",)), shortlist, 1)
    assert second_run is not None
    assert [entry.score if entry is not None else None for entry in second_run] == [0.88, 0.77]
    assert llm.calls == 3
    assert scorer.cached_batch_count == 2


def test_default_llm_batch_size_is_twenty_and_example_config_matches() -> None:
    assert RankingSettings().llm_batch_size == 20
    example = Path(__file__).resolve().parents[3] / "config" / "runtime_config.example.yaml"
    text = example.read_text(encoding="utf-8")
    assert "llm_batch_size: 20" in text
