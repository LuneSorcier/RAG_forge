import json
import re
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import override

import pytest
from pydantic import BaseModel

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import JsonValue, LanguageCode, RuntimeOpenRequest
from m03_llm_gateway.contracts import CompletionRequest, CompletionResult, LlmGateway
from m04_embeddings.api import FakeEmbeddingEngine
from m05_query_planner.contracts import BriefDraft, InterlanguageResolver
from m06_harvest_core.contracts import HarvestProvider, ProviderResponseInvalid
from m10_acquisition_planner.api import plan_from_json
from m10_acquisition_planner.contracts import RankingSettings
from m11_staging_guard.api import NoExtendedAccess
from m11_staging_guard.contracts import DestinationPolicy
from m15_pipeline.build_flow import BuildJob, BuildRequest, _plan_and_acquire
from m15_pipeline.contracts import BuildSettings, PipelineEvent
from m15_pipeline.demo.adapters import DemoHttpClient, DemoLocator
from m15_pipeline.demo.answers import brief_draft_answer
from m15_pipeline.events import EventEmitter
from m15_pipeline.services import AcquisitionServices, PlanningServices, production_planning

OPENALEX_URL: str = "https://api.openalex.org/works"
GOOGLE_BOOKS_URL: str = "https://www.googleapis.com/books/v1/volumes"
OAPEN_URL: str = "https://library.oapen.org/rest/search"
OPEN_LIBRARY_URL: str = "https://openlibrary.org/search.json"
ARCHIVE_URL: str = "https://archive.org/advancedsearch.php"
CANDIDATE_PATTERN: re.Pattern[str] = re.compile(
    r"Candidate (\d+):\n<untrusted_source_text>\nTitle: (.*)\n"
)
EXPECTED_BOOK_TITLES: frozenset[str] = frozenset(
    {
        "Many Voices One Song: Shared Power with Sociocracy",
        "Democratic Consent Governance",
        "Sociocracy: The Organization of Decision-Making",
    }
)
WIRED_BOOK_PROVIDERS: frozenset[str] = frozenset(
    {"openalex", "open_library", "internet_archive", "google_books", "doab_oapen"}
)


class BookTestHttp(DemoHttpClient):
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str]]] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (headers, secret_params)
        copied = dict(params)
        self.calls.append((url, copied))
        return _fake_response(url, copied)


class PlanAndScoreLlm(LlmGateway):
    def __init__(self, brief_json: str) -> None:
        self._brief_json = brief_json

    @override
    def complete[T: BaseModel](
        self, request: CompletionRequest, response_model: type[T]
    ) -> CompletionResult[T]:
        if response_model is BriefDraft:
            value = response_model.model_validate_json(self._brief_json)
            return CompletionResult(value=value, model="fake-u07", attempts_used=1)
        scores: list[JsonValue] = [
            {
                "number": int(num),
                "score": 0.70 if title in EXPECTED_BOOK_TITLES else 0.95,
                "rationale": f"Scored {title}",
            }
            for num, title in CANDIDATE_PATTERN.findall(request.user_prompt)
        ]
        value = response_model.model_validate({"scores": scores})
        return CompletionResult(value=value, model="fake-u07", attempts_used=1)

    @override
    def ping(self) -> bool:
        return True


class FixedEnglishLabel(InterlanguageResolver):
    @override
    def resolve_labels(
        self, concept: str, languages: tuple[LanguageCode, ...]
    ) -> Mapping[LanguageCode, str]:
        _ = (concept, languages)
        return {"en": "Sociocracy"}


def _openalex_response(params: dict[str, str]) -> JsonValue:
    if params.get("filter") == "type:book|monograph":
        book: dict[str, JsonValue] = {
            "id": "https://openalex.org/WBOOK1",
            "doi": "https://doi.org/10.5555/endenburg-book",
            "display_name": "Sociocracy: The Organization of Decision-Making",
            "type": "monograph",
            "publication_year": 1998,
            "language": "en",
            "authorships": [{"author": {"display_name": "Gerard Endenburg"}}],
        }
        return {"results": [book]}
    return {
        "results": [
            {
                "id": f"https://openalex.org/W{idx}",
                "doi": f"https://doi.org/10.5555/soc-paper-{idx}",
                "display_name": f"Sociocracy Consent Governance Study {idx}",
                "type": "article",
                "publication_year": 2023,
                "language": "en",
                "authorships": [{"author": {"display_name": "A. Scholar"}}],
            }
            for idx in range(1, 17)
        ]
    }


def _static_responses() -> dict[str, JsonValue]:
    google_volume: dict[str, JsonValue] = {
        "title": "Many Voices One Song",
        "subtitle": "Shared Power with Sociocracy",
        "authors": ["Ted J. Rau", "Jerry Koch-Gonzalez"],
        "publishedDate": "2018",
        "description": "Sociocracy consent governance handbook.",
        "industryIdentifiers": [{"type": "ISBN_13", "identifier": "9781949183009"}],
        "language": "en",
        "infoLink": "https://books.google.com/books?id=mvos",
    }
    oapen_item: dict[str, JsonValue] = {
        "handle": "20.500.12657/77777",
        "metadata": [
            {"key": "dc.title", "value": "Democratic Consent Governance"},
            {"key": "dc.contributor.author", "value": "Buck, John"},
            {"key": "dc.identifier.isbn", "value": "9783030777777"},
            {"key": "dc.language", "value": "en"},
        ],
        "bitstreams": [
            {
                "name": "book.pdf",
                "bundleName": "ORIGINAL",
                "mimeType": "application/pdf",
                "retrieveLink": "/bitstream/handle/20.500.12657/77777/book.pdf",
            }
        ],
    }
    return {
        GOOGLE_BOOKS_URL: {"totalItems": 1, "items": [{"volumeInfo": google_volume}]},
        OAPEN_URL: [oapen_item],
        OPEN_LIBRARY_URL: {"docs": []},
        ARCHIVE_URL: {"response": {"docs": []}},
    }


def _fake_response(url: str, params: dict[str, str]) -> JsonValue:
    if url == OPENALEX_URL:
        return _openalex_response(params)
    static = _static_responses()
    if url in static:
        return static[url]
    raise ProviderResponseInvalid(url)


def _sociocracy_brief_json() -> str:
    draft = json.loads(brief_draft_answer()) | {
        "canonical_title": "Sociocracy and Consent Governance",
        "core_themes": ["sociocracy", "consent governance"],
        "language_order": ["en"],
        "mandatory_anchors": ["Sociocracy"],
        "canonical_works": [
            {"title": "Many Voices One Song", "authors": ["Ted J. Rau"], "work_kind": "book"}
        ],
        "domain_profile": "social_governance_business",
    }
    return json.dumps(draft)


def _build_book_job(
    context: RuntimeContext, http: BookTestHttp, events: list[PipelineEvent]
) -> BuildJob:
    engine = FakeEmbeddingEngine()
    wired = production_planning(context, engine)
    selected: tuple[HarvestProvider, ...] = tuple(
        item for item in wired.providers if item.name in WIRED_BOOK_PROVIDERS
    )
    request = BuildRequest(
        "sociocracy",
        "Sociocracy governance",
        "quick",
        "review_plan",
        ("en",),
        None,
        BuildSettings(),
    )
    planning = PlanningServices(
        PlanAndScoreLlm(_sociocracy_brief_json()),
        engine,
        selected,
        DemoLocator(),
        http,
        FixedEnglishLabel(),
    )
    acquisition = AcquisitionServices(
        engine, NoExtendedAccess(), DestinationPolicy(user_agent="RAG-Forge/1.0")
    )
    return BuildJob(request, planning, acquisition, EventEmitter(context, events.append))


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def test_production_planning_wires_updated_m07_and_m08_book_providers(
    context: RuntimeContext,
) -> None:
    services = production_planning(context, FakeEmbeddingEngine())
    by_name = {provider.name: provider for provider in services.providers}
    assert WIRED_BOOK_PROVIDERS.issubset(by_name)
    assert by_name["openalex"].source_kinds == ("academic_paper", "book")
    for name in ("open_library", "internet_archive", "google_books", "doab_oapen"):
        assert by_name[name].source_kinds == ("book",)


def test_pipeline_discovers_books_and_reserves_primary_book_slots(
    context: RuntimeContext,
) -> None:
    ranking = RankingSettings(min_semantic_score=0.35, max_language_share=1.0, min_book_share=0.15)
    write_section(context, "ranking", ranking)
    http = BookTestHttp()
    events: list[PipelineEvent] = []
    summary = _plan_and_acquire(context, _build_book_job(context, http, events))
    assert summary.status == "paused_for_review"
    assert any(
        url == OPENALEX_URL
        and params.get("filter") == "type:book|monograph"
        and params.get("sort") == "cited_by_count:desc"
        for url, params in http.calls
    )
    assert any(
        url == GOOGLE_BOOKS_URL and "Many Voices One Song" in params.get("q", "")
        for url, params in http.calls
    )
    assert any(
        url == OAPEN_URL and "Many Voices One Song" in params.get("query", "")
        for url, params in http.calls
    )
    plan_file = context.paths.knowledge_bases_dir / "sociocracy" / "acquisition_plan.json"
    plan = plan_from_json(plan_file.read_text(encoding="utf-8"))
    primary_books = {
        item.title for item in plan.items if item.role == "primary" and item.source_kind == "book"
    }
    assert EXPECTED_BOOK_TITLES.issubset(primary_books)
    assert events[-1].staging_files_active == 0
