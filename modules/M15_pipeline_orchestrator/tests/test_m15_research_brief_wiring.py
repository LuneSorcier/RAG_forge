import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import LanguageCode, RuntimeOpenRequest, SourceKind
from m03_llm_gateway.api import FakeLlmGateway
from m04_embeddings.api import FakeEmbeddingEngine
from m05_query_planner.contracts import (
    CanonicalWorkHint,
    InterlanguageResolver,
    SemanticResearchBrief,
)
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    OpenAccessLocator,
    PoliteHttpClient,
)
from m11_staging_guard.api import NoExtendedAccess
from m11_staging_guard.contracts import DestinationPolicy
from m15_pipeline.build_flow import BuildJob, BuildRequest, _plan_and_acquire
from m15_pipeline.contracts import BuildSettings, PipelineEvent
from m15_pipeline.conversions import harvest_query
from m15_pipeline.demo.adapters import DemoHttpClient
from m15_pipeline.demo.answers import brief_draft_answer
from m15_pipeline.events import EventEmitter
from m15_pipeline.services import (
    AcquisitionServices,
    PlanningServices,
)


class QueryRecorder(HarvestProvider):
    def __init__(self, name: str) -> None:
        self._name = name
        self.queries: list[HarvestQuery] = []

    @property
    @override
    def name(self) -> str:
        return self._name

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper",)

    @property
    @override
    def priority_rank(self) -> int:
        return 1

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        _ = http
        self.queries.append(query)
        return ()


class NoLinks(OpenAccessLocator):
    @override
    def locate(self, doi: str, http: PoliteHttpClient) -> tuple[str, ...]:
        _ = (doi, http)
        return ()


class FixedLabels(InterlanguageResolver):
    @override
    def resolve_labels(
        self, concept: str, languages: tuple[LanguageCode, ...]
    ) -> Mapping[LanguageCode, str]:
        _ = (concept, languages)
        return {"en": "Verified topic name"}


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def _brief(**changes: object) -> SemanticResearchBrief:
    return SemanticResearchBrief(
        topic_slug="sociocracy",
        canonical_title="Sociocracy",
        subject_domain="governance",
        prompt_language="en",
        core_themes=("sociocracy",),
        sub_questions=(),
        query_sets=(),
        inclusion_criteria=(),
        exclusion_criteria=(),
        source_budget=5,
        reserve_budget=2,
        brief_hash="0" * 64,
        planning_mode="llm",
    ).model_copy(update=changes)


def test_harvest_query_carries_anchors_canonical_lookups_and_domain() -> None:
    brief = _brief(
        mandatory_anchors=("Sociocracy",),
        canonical_works=(
            CanonicalWorkHint(
                title="Many Voices One Song", authors=("Ted J. Rau", "Jerry Koch-Gonzalez")
            ),
            CanonicalWorkHint(title="Sociocracy 3.0 Practical Guide", work_kind="website"),
            CanonicalWorkHint(title="Many Voices One Song", authors=("Ted J. Rau",)),
        ),
        domain_profile="social_governance_business",
    )
    query = harvest_query(brief, 7)
    assert query.mandatory_anchors == ("Sociocracy",)
    assert query.canonical_work_queries == (
        "Many Voices One Song Ted J. Rau",
        "Sociocracy 3.0 Practical Guide",
    )
    assert query.domain_profile == "social_governance_business"
    assert query.max_candidates_per_provider_language == 7


def test_harvest_query_from_a_plain_brief_stays_neutral() -> None:
    query = harvest_query(_brief(), 7)
    assert query.mandatory_anchors == ()
    assert query.canonical_work_queries == ()
    assert query.domain_profile == "general"


def _build_job(
    context: RuntimeContext,
    draft_json: str,
    providers: tuple[HarvestProvider, ...],
    events: list[PipelineEvent],
) -> BuildJob:
    engine = FakeEmbeddingEngine()
    request = BuildRequest(
        topic_slug="routing",
        prompt="Offline Hybrid RAG",
        depth_profile="quick",
        execution_mode="full_auto",
        search_languages=("en",),
        demo_variant=None,
        settings=BuildSettings(),
    )
    planning = PlanningServices(
        llm=FakeLlmGateway(answers=(draft_json,)),
        engine=engine,
        providers=providers,
        locator=NoLinks(),
        http=DemoHttpClient(),
        interlanguage_resolver=FixedLabels(),
    )
    acquisition = AcquisitionServices(
        engine=engine,
        extended=NoExtendedAccess(),
        policy=DestinationPolicy(user_agent="RAG-Forge/1.0"),
    )
    return BuildJob(request, planning, acquisition, EventEmitter(context, events.append))


def test_build_routes_providers_and_queries_from_the_brief(context: RuntimeContext) -> None:
    draft = json.loads(brief_draft_answer()) | {
        "mandatory_anchors": ["Hybrid search"],
        "canonical_works": [{"title": "Speech and Language Processing", "authors": ["Jurafsky"]}],
        "domain_profile": "social_governance_business",
    }
    openalex, pubmed = QueryRecorder("openalex"), QueryRecorder("pubmed")
    events: list[PipelineEvent] = []
    job = _build_job(context, json.dumps(draft), (openalex, pubmed), events)
    summary = _plan_and_acquire(context, job)
    assert pubmed.queries == []
    seen = openalex.queries[0]
    assert seen.canonical_work_queries == ("Speech and Language Processing Jurafsky",)
    assert seen.mandatory_anchors == ("Hybrid search", "Verified topic name")
    assert seen.language_queries[0].academic_queries[0] == "Verified topic name"
    diagnostics = {item.provider_name: item for item in summary.provider_diagnostics}
    assert diagnostics["pubmed"].status == "ok"
    assert "social_governance_business" in (diagnostics["pubmed"].message or "")
    assert events[-1].staging_files_active == 0
