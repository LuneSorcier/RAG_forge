from collections.abc import Sequence
from pathlib import Path
from typing import override

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.api import FakeLlmGateway
from m04_embeddings.contracts import E5_DIMENSIONS, EmbeddingBatch, EmbeddingEngine, EmbeddingUsage
from m05_query_planner.contracts import LocalizedQuerySet, SemanticResearchBrief
from m06_harvest_core.contracts import DiscoveredCandidate, HarvestBatch
from m10_acquisition_planner.contracts import AcquisitionPlanRequest, PlannerAdapters
from m10_acquisition_planner.planner import build_plan
from m10_acquisition_planner.selftest.builders import ListLocator, candidate, scores_json
from m10_acquisition_planner.selftest.fakes import OfflineHttpClient

FLAT_RELEVANCE = 0.7
MANUAL = "Many Voices One Song: Shared Power with Sociocracy"
RIVER = "Dynamic governance of river basins"
GERMAN = "Soziokratie in der Praxis"
GERMAN_OFF_TOPIC = "Kuchenrezepte aus dem Schwarzwald"


class FlatEngine(EmbeddingEngine):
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
        vector = (1.0,) + (0.0,) * (E5_DIMENSIONS - 1)
        return EmbeddingBatch(
            model_id=self.model_id, dimensions=E5_DIMENSIONS, vectors=(vector,) * len(texts)
        )

    @override
    def count_tokens(self, text: str) -> int:
        return len(text.split())

    @override
    def relevance(self, cosine: float) -> float:
        _ = cosine
        return FLAT_RELEVANCE


def _brief(**changes: object) -> SemanticResearchBrief:
    base = SemanticResearchBrief(
        topic_slug="sociocracy",
        canonical_title="Sociocracy and Dynamic Governance for Organizations",
        subject_domain="governance",
        prompt_language="en",
        core_themes=("Sociocracy", "dynamic governance"),
        sub_questions=(),
        query_sets=(
            LocalizedQuerySet(
                language="en",
                academic_queries=(
                    "Sociocracy",
                    "sociocracy consent decision making",
                    "Many Voices One Song Ted Rau",
                ),
                book_queries=(
                    "Sociocracy",
                    "sociocracy implementation handbook",
                    "We the People John Buck",
                ),
                web_queries=("Sociocracy", "sociocracy case studies", "Gerard Endenburg"),
            ),
            LocalizedQuerySet(
                language="de",
                academic_queries=("Soziokratie", "Soziokratie Konsent Verfahren"),
                book_queries=("Soziokratie", "Soziokratie Handbuch"),
                web_queries=("Soziokratie", "Soziokratie Beispiele"),
            ),
        ),
        inclusion_criteria=(),
        exclusion_criteria=(),
        source_budget=5,
        reserve_budget=2,
        brief_hash="0" * 64,
        planning_mode="llm",
    )
    return base.model_copy(update=changes)


def _candidates() -> tuple[DiscoveredCandidate, ...]:
    return (
        candidate(MANUAL, "https://a.example.org/1", abstract_or_snippet="A manual."),
        candidate(RIVER, "https://a.example.org/2", abstract_or_snippet="Water policy."),
        candidate(GERMAN, "https://a.example.org/3", language="de", abstract_or_snippet="Praxis."),
        candidate(
            GERMAN_OFF_TOPIC, "https://a.example.org/4", language="de", abstract_or_snippet="Torte."
        ),
    )


def _titles(tmp_path: Path, brief: SemanticResearchBrief, llm: FakeLlmGateway) -> set[str]:
    adapters = PlannerAdapters(
        llm=llm,
        engine=FlatEngine(),
        locator=ListLocator(lambda _doi: ()),
        http=OfflineHttpClient(),
    )
    request = AcquisitionPlanRequest(
        brief=brief,
        harvest_batch=HarvestBatch(
            topic_slug="sociocracy", candidates=_candidates(), provider_statuses=()
        ),
    )
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        return {item.title for item in build_plan(context, request, adapters).items}


def test_mandatory_anchors_replace_title_and_theme_anchors(tmp_path: Path) -> None:
    themed = _titles(tmp_path, _brief(), FakeLlmGateway(reachable=False))
    assert RIVER in themed
    anchored = _titles(
        tmp_path, _brief(mandatory_anchors=("Sociocracy",)), FakeLlmGateway(reachable=False)
    )
    assert anchored == {MANUAL, GERMAN}


def test_anchors_without_a_usable_word_fall_back_to_title_and_themes(tmp_path: Path) -> None:
    expected = _titles(tmp_path, _brief(), FakeLlmGateway(reachable=False))
    for anchors in ((" ",), ("AI",)):
        brief = _brief(mandatory_anchors=anchors)
        assert _titles(tmp_path, brief, FakeLlmGateway(reachable=False)) == expected


def test_disambiguation_exclusions_reach_the_llm_scoring_prompt(tmp_path: Path) -> None:
    llm = FakeLlmGateway(answers=(scores_json((1, 0.9), (2, 0.9), (3, 0.9), (4, 0.9)),))
    brief = _brief(disambiguation_exclusions=("Biological tissue (组织)", " ", "Hydraulics"))
    _titles(tmp_path, brief, llm)
    user_prompt = llm.recorded_prompts[0][1]
    assert "Unrelated meanings: Biological tissue (组织); Hydraulics\n" in user_prompt
    assert "score close to 0" in user_prompt
    assert user_prompt.index("Unrelated meanings") < user_prompt.index("Candidate 1:")


def test_scoring_prompt_is_unchanged_without_exclusions(tmp_path: Path) -> None:
    llm = FakeLlmGateway(answers=(scores_json((1, 0.9), (2, 0.9), (3, 0.9), (4, 0.9)),))
    _titles(tmp_path, _brief(disambiguation_exclusions=(" ",)), llm)
    assert llm.recorded_prompts[0][1].startswith(
        "Research topic: Sociocracy and Dynamic Governance for Organizations\n"
        "Core themes: Sociocracy; dynamic governance\n"
        "Score each of the 4 candidates below.\n\nCandidate 1:\n"
    )
