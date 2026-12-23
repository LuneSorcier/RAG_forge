import builtins
from collections.abc import Mapping
from types import MappingProxyType
from typing import Literal, Protocol, Self

from pydantic import BaseModel, Field, field_validator

from m02_runtime.contracts import SUPPORTED_LANGUAGES, DepthProfileName, LanguageCode

__all__ = (
    "DEFAULT_LANGUAGES_PER_PROFILE",
    "EMPTY_PROMPT_MESSAGE",
    "MODULE_ID",
    "BriefDraft",
    "BriefSettings",
    "CanonicalWorkHint",
    "DomainProfile",
    "EmptyPrompt",
    "InterlanguageResolver",
    "LocalizedQuerySet",
    "PlanningMode",
    "QueryRepair",
    "QuerySetDraft",
    "ResearchPromptInput",
    "SemanticResearchBrief",
)

type PlanningMode = Literal["llm", "deterministic_fallback"]
type DomainProfile = Literal[
    "stem_biomed",
    "stem_cs_physics",
    "social_governance_business",
    "humanities",
    "general",
]
type CanonicalWorkKind = Literal["book", "paper", "standard", "website"]

MODULE_ID: str = "M05"
EMPTY_PROMPT_MESSAGE: str = "Please type a research topic"
MIN_LANGUAGES_PER_PROFILE: int = 1
DEFAULT_LANGUAGES_PER_PROFILE: MappingProxyType[DepthProfileName, int] = MappingProxyType(
    {
        "quick": 6,
        "standard": 12,
        "deep": 20,
        "mariana_deep": 33,
    }
)


def _default_languages_per_profile() -> dict[DepthProfileName, int]:
    return dict(DEFAULT_LANGUAGES_PER_PROFILE)


class BriefSettingsError(ValueError):
    @classmethod
    def boolean_language_count(cls) -> Self:
        return cls("languages_per_profile count must be an integer, not a boolean")

    @classmethod
    def non_positive_language_count(cls, profile: DepthProfileName, count: int) -> Self:
        return cls(f"languages_per_profile.{profile} must be >= 1, got {count}")


class BriefSettings(BaseModel, frozen=True, extra="forbid"):
    search_languages: tuple[LanguageCode, ...] = Field(
        default=SUPPORTED_LANGUAGES,
        min_length=1,
        description="Candidate search languages in operator preference order",
    )
    languages_per_profile: dict[DepthProfileName, int] = Field(
        default_factory=_default_languages_per_profile,
        description="Number of search languages kept for each depth profile",
    )
    default_prompt_language: LanguageCode = Field(
        default="en",
        description="Fallback language when prompt script is Latin or undetermined",
    )

    @field_validator("languages_per_profile", mode="before")
    @classmethod
    def _reject_boolean_counts(cls, value: object) -> object:
        if isinstance(value, Mapping):
            for count in value.values():
                if isinstance(count, bool):
                    raise BriefSettingsError.boolean_language_count()
        return value

    @field_validator("languages_per_profile", mode="after")
    @classmethod
    def _validate_and_fill_counts(
        cls,
        value: dict[DepthProfileName, int],
    ) -> dict[DepthProfileName, int]:
        for profile, count in value.items():
            if count < MIN_LANGUAGES_PER_PROFILE:
                raise BriefSettingsError.non_positive_language_count(profile, count)
        return {**DEFAULT_LANGUAGES_PER_PROFILE, **value}


class ResearchPromptInput(BaseModel, frozen=True, extra="forbid"):
    prompt_text: str = Field(description="Natural-language research topic entered by the operator")
    depth_profile: DepthProfileName = Field(
        description="Acquisition depth profile controlling budgets and language count"
    )
    search_languages: tuple[LanguageCode, ...] | None = Field(
        default=None,
        description="Optional override for candidate search languages",
    )


class CanonicalWorkHint(BaseModel, frozen=True, extra="forbid"):
    title: str = Field(description="Original title of a seminal work on the topic")
    authors: tuple[str, ...] = Field(default=(), description="Authors of the work, main first")
    work_kind: CanonicalWorkKind = Field(default="book", description="Kind of the seminal work")
    rationale: str = Field(default="", description="Why the work is essential for the topic")


class InterlanguageResolver(Protocol):
    def resolve_labels(
        self, concept: str, languages: tuple[LanguageCode, ...]
    ) -> Mapping[LanguageCode, str]: ...


class LocalizedQuerySet(BaseModel, frozen=True, extra="forbid"):
    language: LanguageCode = Field(description="ISO 639-1 code for these native queries")
    academic_queries: tuple[str, ...] = Field(
        description="Academic search queries in this language"
    )
    book_queries: tuple[str, ...] = Field(description="Book search queries in this language")
    web_queries: tuple[str, ...] = Field(description="Web search queries in this language")


class SemanticResearchBrief(BaseModel, frozen=True, extra="forbid"):
    topic_slug: str = Field(description="Filesystem-safe ASCII slug derived from the prompt")
    canonical_title: str = Field(description="Normalized research topic title")
    subject_domain: str = Field(description="Broad subject taxonomy label for the topic")
    prompt_language: LanguageCode = Field(description="Detected or reported prompt language")
    core_themes: tuple[str, ...] = Field(description="Core thematic concepts for ranking and check")
    sub_questions: tuple[str, ...] = Field(description="Focused research sub-questions")
    query_sets: tuple[LocalizedQuerySet, ...] = Field(
        description="Validated native-language query sets per chosen search language"
    )
    inclusion_criteria: tuple[str, ...] = Field(description="Criteria for including sources")
    exclusion_criteria: tuple[str, ...] = Field(description="Criteria for excluding sources")
    source_budget: int = Field(ge=1, description="Primary source count target from DEPTH_BUDGETS")
    reserve_budget: int = Field(ge=1, description="Reserve source count target from DEPTH_BUDGETS")
    brief_hash: str = Field(description="Canonical SHA-256 hex fingerprint of the brief content")
    planning_mode: PlanningMode = Field(
        description="Whether the brief came from the LLM or deterministic fallback"
    )
    mandatory_anchors: tuple[str, ...] = Field(
        default=(), description="Topic names of which a relevant source must mention at least one"
    )
    canonical_works: tuple[CanonicalWorkHint, ...] = Field(
        default=(), description="Seminal works to look up by title and author"
    )
    key_entities_and_hubs: tuple[str, ...] = Field(
        default=(), description="Key authors, organizations and reference sites of the topic"
    )
    disambiguation_exclusions: tuple[str, ...] = Field(
        default=(), description="Unrelated meanings that share words with the topic"
    )
    domain_profile: DomainProfile = Field(
        default="general", description="Domain used to route harvest providers"
    )


class QuerySetDraft(BaseModel, frozen=True, extra="forbid"):
    language: str = Field(description="ISO 639-1 language code reported by the LLM")
    academic_queries: tuple[str, ...] = Field(description="Draft academic queries")
    book_queries: tuple[str, ...] = Field(description="Draft book queries")
    web_queries: tuple[str, ...] = Field(description="Draft web queries")


class BriefDraft(BaseModel, frozen=True, extra="forbid"):
    prompt_language: str = Field(description="ISO 639-1 prompt language reported by the LLM")
    canonical_title: str = Field(description="Draft canonical title")
    subject_domain: str = Field(description="Draft subject domain")
    core_themes: tuple[str, ...] = Field(description="Draft core themes")
    sub_questions: tuple[str, ...] = Field(description="Draft sub-questions")
    inclusion_criteria: tuple[str, ...] = Field(description="Draft inclusion criteria")
    exclusion_criteria: tuple[str, ...] = Field(description="Draft exclusion criteria")
    language_order: tuple[str, ...] = Field(
        description="Candidate language codes ordered by likely literature availability"
    )
    query_sets: tuple[QuerySetDraft, ...] = Field(
        description="Draft native-language query sets for the leading languages"
    )
    mandatory_anchors: tuple[str, ...] = Field(
        default=(), description="One to three short topic names, the English name first"
    )
    canonical_works: tuple[CanonicalWorkHint, ...] = Field(
        default=(), description="Seminal works on the topic that certainly exist"
    )
    key_entities_and_hubs: tuple[str, ...] = Field(
        default=(), description="Key authors, organizations and reference sites of the topic"
    )
    disambiguation_exclusions: tuple[str, ...] = Field(
        default=(), description="Unrelated meanings that share words with the topic"
    )
    domain_profile: DomainProfile = Field(
        default="general", description="Best matching domain profile of the topic"
    )


class QueryRepair(BaseModel, frozen=True, extra="forbid"):
    query_sets: tuple[QuerySetDraft, ...] = Field(
        description="Repaired native-language query sets for requested languages"
    )


class EmptyPrompt(builtins.Exception):
    def __init__(self, message: str = EMPTY_PROMPT_MESSAGE) -> None:
        super().__init__(message)
        self.message = message
