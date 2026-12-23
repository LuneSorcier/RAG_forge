from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from m02_runtime.contracts import CanonicalSourceId, LanguageCode, SourceKind
from m03_llm_gateway.contracts import LlmGateway
from m04_embeddings.contracts import EmbeddingEngine
from m05_query_planner.contracts import SemanticResearchBrief
from m06_harvest_core.contracts import HarvestBatch, OpenAccessLocator, PoliteHttpClient

__all__ = (
    "MODULE_ID",
    "PLAN_VERSION",
    "UNTRUSTED_CLOSE_TAG",
    "UNTRUSTED_OPEN_TAG",
    "AcquisitionPlan",
    "AcquisitionPlanRequest",
    "CandidateScore",
    "DownloadChannel",
    "DownloadLink",
    "PlannedSourceItem",
    "PlannerAdapters",
    "RankingMode",
    "RankingSettings",
    "ScoreBatch",
    "SourceRole",
)

type DownloadChannel = Literal["open_link", "open_access_locator"]
type SourceRole = Literal["primary", "reserve"]
type RankingMode = Literal["embedding_plus_llm", "hybrid_partial", "embedding_only"]

MODULE_ID: str = "M10"
PLAN_VERSION: int = 1
UNTRUSTED_OPEN_TAG: str = "<untrusted_source_text>"
UNTRUSTED_CLOSE_TAG: str = "</untrusted_source_text>"


def _reject_bool_value(value: object) -> object:
    if type(value) is bool:
        message = "must be a number, not true or false"
        raise ValueError(message)
    return value


class RankingSettings(BaseModel, frozen=True, extra="forbid"):
    shortlist_factor: int = Field(
        default=3, ge=1, description="Shortlist size as a multiple of the source budget"
    )
    llm_batch_size: int = Field(
        default=20, ge=1, description="Number of shortlisted candidates scored per LLM call"
    )
    min_semantic_score: float = Field(
        default=0.35,
        ge=0.0,
        le=1.0,
        allow_inf_nan=False,
        description="Candidates with a lower semantic score are left out of the plan",
    )
    fallback_min_semantic_score: float = Field(
        default=0.50,
        ge=0.0,
        le=1.0,
        allow_inf_nan=False,
        description="Minimum semantic score when ranking without an LLM",
    )
    max_language_share: float = Field(
        default=0.5,
        gt=0.0,
        le=1.0,
        allow_inf_nan=False,
        description="Largest share of primary slots one language may hold",
    )
    min_book_share: float = Field(
        default=0.15,
        ge=0.0,
        le=1.0,
        allow_inf_nan=False,
        description="Minimum share of primary slots reserved for qualifying books",
    )

    @field_validator(
        "shortlist_factor",
        "llm_batch_size",
        "min_semantic_score",
        "fallback_min_semantic_score",
        "max_language_share",
        "min_book_share",
        mode="before",
    )
    @classmethod
    def _reject_bool(cls, value: object) -> object:
        return _reject_bool_value(value)


class DownloadLink(BaseModel, frozen=True, extra="forbid"):
    url: str = Field(description="Open download URL")
    channel: DownloadChannel = Field(description="How the link was found")


class PlannedSourceItem(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId = Field(description="Canonical Source Identity")
    rank: int = Field(ge=1, description="1-based position in the plan")
    role: SourceRole = Field(description="Primary or reserve slot")
    included: bool = Field(description="Whether the operator keeps this source")
    source_kind: SourceKind = Field(description="Kind of the source")
    title: str = Field(description="Title of the source")
    authors: tuple[str, ...] = Field(description="Authors of the source")
    publication_year: int | None = Field(description="Publication year, if known")
    doi: str | None = Field(description="Normalized DOI, if known")
    isbn: str | None = Field(description="ISBN-13, if known")
    arxiv_id: str | None = Field(description="arXiv id without version, if known")
    license_label: str | None = Field(description="License label, if known")
    download_links: tuple[DownloadLink, ...] = Field(description="Open links, PDF links first")
    discovered_by_providers: tuple[str, ...] = Field(description="Providers that found it")
    language: LanguageCode | None = Field(description="Language of the source, if known")
    language_from_record: bool = Field(description="True when the language came from a record")
    cosine_score: float = Field(
        ge=0.0, le=1.0, allow_inf_nan=False, description="Embedding relevance between 0 and 1"
    )
    llm_score: float | None = Field(
        ge=0.0, le=1.0, allow_inf_nan=False, description="LLM relevance between 0 and 1, or None"
    )
    semantic_score: float = Field(
        ge=0.0, le=1.0, allow_inf_nan=False, description="Combined relevance used for ranking"
    )
    relevance_rationale: str = Field(description="Short reason for the relevance score")

    @field_validator(
        "rank", "publication_year", "cosine_score", "llm_score", "semantic_score", mode="before"
    )
    @classmethod
    def _reject_bool(cls, value: object) -> object:
        return _reject_bool_value(value)


class AcquisitionPlan(BaseModel, frozen=True, extra="forbid"):
    plan_version: int = Field(ge=1, description="Version of the plan format")
    topic_slug: str = Field(description="Topic slug from the brief")
    canonical_title: str = Field(description="Canonical title copied from the brief")
    core_themes: tuple[str, ...] = Field(description="Core themes copied from the brief")
    source_budget: int = Field(ge=1, description="Number of primary slots")
    reserve_budget: int = Field(ge=0, description="Number of reserve slots")
    deduplicated_removed_count: int = Field(ge=0, description="Candidates merged away")
    ranking_mode: RankingMode = Field(description="Whether the LLM took part in ranking")
    items: tuple[PlannedSourceItem, ...] = Field(description="Primary then reserve items")
    localized_topic_queries: dict[LanguageCode, str] = Field(
        default_factory=dict,
        description="Per-language topic queries preserved for post-extraction relevance checks",
    )

    @field_validator(
        "plan_version",
        "source_budget",
        "reserve_budget",
        "deduplicated_removed_count",
        mode="before",
    )
    @classmethod
    def _reject_bool(cls, value: object) -> object:
        return _reject_bool_value(value)

    @model_validator(mode="after")
    def _check_ranking_mode(self) -> "AcquisitionPlan":
        if self.ranking_mode == "embedding_plus_llm":
            valid = all(item.llm_score is not None for item in self.items)
        elif self.ranking_mode == "embedding_only":
            valid = all(item.llm_score is None for item in self.items)
        else:
            valid = any(item.llm_score is not None for item in self.items)
        if not valid:
            message = "llm_score presence must match ranking_mode"
            raise ValueError(message)
        return self


class AcquisitionPlanRequest(BaseModel, frozen=True, extra="forbid"):
    brief: SemanticResearchBrief = Field(description="Research brief that drives ranking")
    harvest_batch: HarvestBatch = Field(description="Harvested candidates to plan from")
    excluded_canonical_ids: tuple[CanonicalSourceId, ...] = Field(
        default=(), description="Sources that must not appear in the plan"
    )


@dataclass(frozen=True)
class PlannerAdapters:
    llm: LlmGateway
    engine: EmbeddingEngine
    locator: OpenAccessLocator
    http: PoliteHttpClient


class CandidateScore(BaseModel, frozen=True, extra="forbid"):
    number: int = Field(ge=1, description="1-based position of the candidate in the batch")
    score: float = Field(allow_inf_nan=False, description="Relevance from 0 to 1")
    rationale: str = Field(description="One short sentence explaining the score")

    @field_validator("number", "score", mode="before")
    @classmethod
    def _reject_bool(cls, value: object) -> object:
        return _reject_bool_value(value)


class ScoreBatch(BaseModel, frozen=True, extra="forbid"):
    scores: tuple[CandidateScore, ...] = Field(
        min_length=1, description="One score per batch candidate"
    )
