from collections.abc import Sequence
from pathlib import Path
from typing import override

from pydantic import BaseModel

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.contracts import (
    CompletionRequest,
    CompletionResult,
    LlmGateway,
    LlmUnavailable,
)
from m04_embeddings.contracts import E5_DIMENSIONS, EmbeddingBatch, EmbeddingEngine, EmbeddingUsage
from m05_query_planner.contracts import LocalizedQuerySet, SemanticResearchBrief
from m06_harvest_core.contracts import DiscoveredCandidate, HarvestBatch
from m10_acquisition_planner.contracts import (
    AcquisitionPlan,
    AcquisitionPlanRequest,
    PlannerAdapters,
)
from m10_acquisition_planner.merging import deduplicate
from m10_acquisition_planner.planner import build_plan
from m10_acquisition_planner.prompts import build_score_request
from m10_acquisition_planner.selftest.builders import ListLocator, candidate
from m10_acquisition_planner.selftest.fakes import OfflineHttpClient

FLAT_RELEVANCE = 0.7
INCLUSION = ("Peer-reviewed studies of sociocratic organizations", "Practitioner handbooks")
EXCLUSION = ("Sociology textbooks unrelated to sociocracy",)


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
        _ = cosine
        return FLAT_RELEVANCE


class RecordingUnavailableLlm(LlmGateway):
    def __init__(self) -> None:
        self.prompts: list[str] = []

    @override
    def complete[T: BaseModel](
        self, request: CompletionRequest, response_model: type[T]
    ) -> CompletionResult[T]:
        _ = response_model
        self.prompts.append(request.user_prompt)
        raise LlmUnavailable.unreachable()

    @override
    def ping(self) -> bool:
        return False


def test_build_score_request_includes_criteria_when_provided() -> None:
    batch = deduplicate((candidate("Sociocracy handbook", "https://a.example.org/1"),))
    request = build_score_request(
        "Sociocracy",
        ("consent",),
        batch,
        inclusion_criteria=INCLUSION,
        exclusion_criteria=EXCLUSION,
    )
    assert f"Inclusion criteria: {'; '.join(INCLUSION)}" in request.user_prompt
    assert f"Exclusion criteria: {'; '.join(EXCLUSION)}" in request.user_prompt
    assert request.user_prompt.index("Exclusion criteria") < request.user_prompt.index(
        "Candidate 1:"
    )


def test_build_score_request_without_criteria_is_unchanged() -> None:
    batch = deduplicate((candidate("Sociocracy handbook", "https://a.example.org/1"),))
    request = build_score_request("Sociocracy", ("consent", "circles"), batch)
    assert "criteria" not in request.user_prompt.casefold()
    assert request.user_prompt.startswith(
        "Research topic: Sociocracy\nCore themes: consent; circles\n"
        "Score each of the 1 candidates below.\n\nCandidate 1:\n"
    )


def test_build_score_request_ignores_blank_criteria() -> None:
    batch = deduplicate((candidate("Sociocracy handbook", "https://a.example.org/1"),))
    plain = build_score_request("Sociocracy", ("consent",), batch)
    blank = build_score_request(
        "Sociocracy",
        ("consent",),
        batch,
        inclusion_criteria=("  ", ""),
        exclusion_criteria=("",),
    )
    mixed = build_score_request(
        "Sociocracy", ("consent",), batch, inclusion_criteria=(" ", " Handbooks ")
    )
    assert blank.user_prompt == plain.user_prompt
    assert "Inclusion criteria: Handbooks\n" in mixed.user_prompt
    assert "Exclusion criteria" not in mixed.user_prompt


def _brief() -> SemanticResearchBrief:
    return SemanticResearchBrief(
        topic_slug="sociocracy",
        canonical_title="Sociocracy and Dynamic Governance for Organizations",
        subject_domain="governance",
        prompt_language="en",
        core_themes=("Sociocracy", "dynamic governance", "consent decision making"),
        sub_questions=(),
        query_sets=(
            LocalizedQuerySet(
                language="pt",
                academic_queries=("Sociocracia",),
                book_queries=("sociocracia governança dinâmica",),
                web_queries=(),
            ),
        ),
        inclusion_criteria=INCLUSION,
        exclusion_criteria=EXCLUSION,
        source_budget=5,
        reserve_budget=2,
        brief_hash="0" * 64,
        planning_mode="llm",
    )


def _wiring_candidates() -> tuple[DiscoveredCandidate, ...]:
    return (
        candidate(
            "Many Voices One Song: Shared Power with Sociocracy",
            "https://a.example.org/en",
            abstract_or_snippet="A practical manual.",
        ),
        candidate(
            "Sociocracia: um guia prático para organizações",
            "https://a.example.org/pt",
            language="pt",
            abstract_or_snippet="Um manual prático.",
        ),
        candidate(
            "Receitas tradicionais de bolo de cenoura",
            "https://a.example.org/off",
            language="pt",
            abstract_or_snippet="Culinária caseira.",
        ),
    )


def _build(
    tmp_path: Path, brief: SemanticResearchBrief, llm: RecordingUnavailableLlm
) -> AcquisitionPlan:
    adapters = PlannerAdapters(
        llm=llm,
        engine=FlatEmbeddingEngine(),
        locator=ListLocator(lambda _doi: ()),
        http=OfflineHttpClient(),
    )
    request = AcquisitionPlanRequest(
        brief=brief,
        harvest_batch=HarvestBatch(
            topic_slug="sociocracy", candidates=_wiring_candidates(), provider_statuses=()
        ),
    )
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        return build_plan(context, request, adapters)


def test_planner_wires_criteria_and_localized_anchors(tmp_path: Path) -> None:
    llm = RecordingUnavailableLlm()
    plan = _build(tmp_path, _brief(), llm)
    assert plan.ranking_mode == "embedding_only"
    assert sorted(item.title for item in plan.items) == [
        "Many Voices One Song: Shared Power with Sociocracy",
        "Sociocracia: um guia prático para organizações",
    ]
    assert llm.prompts
    assert "Inclusion criteria: " in llm.prompts[0]
    assert "Exclusion criteria: " in llm.prompts[0]
    logs = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (tmp_path / "app-runtime-logs").rglob("*.jsonl")
    )
    assert "lexical_anchor_penalty_applied" in logs


def test_planner_anchors_non_english_prompt_language_on_its_own_queries(tmp_path: Path) -> None:
    brief = _brief().model_copy(
        update={
            "canonical_title": "Sociocracy",
            "core_themes": ("Sociocracy", "dynamic governance"),
            "prompt_language": "pt",
            "query_sets": (
                LocalizedQuerySet(
                    language="pt",
                    academic_queries=("Sociocracia governança dinâmica administração pública",),
                    book_queries=("Manual de Implementação de Modelos Sociocráticos",),
                    web_queries=("como adaptar a sociocracia melhorias estruturais",),
                ),
            ),
        }
    )
    plan = _build(tmp_path, brief, RecordingUnavailableLlm())
    scores = {item.title: item.semantic_score for item in plan.items}
    assert scores["Sociocracia: um guia prático para organizações"] == FLAT_RELEVANCE
    assert "Receitas tradicionais de bolo de cenoura" not in scores
