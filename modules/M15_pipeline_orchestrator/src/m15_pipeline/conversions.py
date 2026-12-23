from dataclasses import dataclass
from typing import Literal

from m05_query_planner.contracts import CanonicalWorkHint, SemanticResearchBrief
from m06_harvest_core.contracts import HarvestQuery, LanguageQueries
from m10_acquisition_planner.contracts import AcquisitionPlan, PlannedSourceItem
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    StagedArtifact,
    TargetLink,
    TargetLinkChannel,
)
from m13_content_extractor.contracts import ExtractionOutcome, ExtractionRequest
from m14_knowledge_store.contracts import (
    ChunkInput,
    HybridQueryResponse,
    PackSummary,
    SourceCommitRecord,
    SourceOutcomeRecord,
    SourceSummary,
)
from m15_pipeline.contracts import (
    PackSummaryView,
    QueryHit,
    QueryResult,
    ReviewItem,
    ReviewPlanView,
    SourceView,
)

type RecordedOutcome = Literal["rejected", "skipped_unavailable", "deferred_human", "failed"]
type CommittedVerdict = Literal["VALID_EMBEDDED_TEXT", "VALID_OCR_TEXT"]


@dataclass(frozen=True)
class OutcomeNote:
    outcome: RecordedOutcome
    reason_code: str
    detail: str
    verdict_code: str | None = None


def _canonical_work_queries(works: tuple[CanonicalWorkHint, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(" ".join((work.title, *work.authors[:1])) for work in works))


def harvest_query(brief: SemanticResearchBrief, max_candidates: int) -> HarvestQuery:
    return HarvestQuery(
        topic_slug=brief.topic_slug,
        language_queries=tuple(
            LanguageQueries(
                language=query_set.language,
                academic_queries=query_set.academic_queries,
                book_queries=query_set.book_queries,
                web_queries=query_set.web_queries,
            )
            for query_set in brief.query_sets
        ),
        max_candidates_per_provider_language=max_candidates,
        mandatory_anchors=brief.mandatory_anchors,
        canonical_work_queries=_canonical_work_queries(brief.canonical_works),
        domain_profile=brief.domain_profile,
    )


def acquisition_target(
    item: PlannedSourceItem,
    links: tuple[TargetLink, ...] | None = None,
    *,
    allow_extended: bool = True,
) -> AcquisitionTarget:
    chosen = (
        tuple(TargetLink(url=link.url, channel=link.channel) for link in item.download_links)
        if links is None
        else links
    )
    return AcquisitionTarget(
        canonical_id=item.canonical_id,
        source_kind=item.source_kind,
        title=item.title,
        authors=item.authors,
        publication_year=item.publication_year,
        doi=item.doi,
        isbn=item.isbn,
        links=chosen,
        allow_extended=allow_extended,
    )


def single_link_target(
    item: PlannedSourceItem,
    url: str,
    channel: TargetLinkChannel = "open_link",
) -> AcquisitionTarget:
    return acquisition_target(item, (TargetLink(url=url, channel=channel),), allow_extended=False)


def extraction_request(item: PlannedSourceItem, artifact: StagedArtifact) -> ExtractionRequest:
    return ExtractionRequest(
        canonical_id=item.canonical_id,
        file_path=artifact.path,
        declared_content_type=artifact.content_type_header,
        source_title=item.title,
        source_kind=item.source_kind,
        source_url=artifact.resolved_url,
        requested_url=artifact.requested_url,
        language_hint=item.language,
        hint_from_record=item.language_from_record,
    )


def chunk_inputs(outcome: ExtractionOutcome) -> tuple[ChunkInput, ...]:
    return tuple(
        ChunkInput(
            chunk_index=chunk.chunk_index,
            heading_path=chunk.heading_path,
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            text=chunk.markdown_text,
        )
        for chunk in outcome.chunks
    )


def committed_verdict(outcome: ExtractionOutcome) -> CommittedVerdict:
    verdict_code = outcome.verdict.verdict_code
    if verdict_code == "VALID_OCR_TEXT":
        return "VALID_OCR_TEXT"
    if verdict_code == "VALID_EMBEDDED_TEXT":
        return "VALID_EMBEDDED_TEXT"
    message = f"cannot commit a source with verdict {verdict_code}"
    raise ValueError(message)


def commit_record(
    item: PlannedSourceItem, artifact: StagedArtifact, outcome: ExtractionOutcome
) -> SourceCommitRecord:
    return SourceCommitRecord(
        canonical_id=item.canonical_id,
        title=item.title,
        authors=item.authors,
        publication_year=item.publication_year,
        doi=item.doi,
        isbn=item.isbn,
        arxiv_id=item.arxiv_id,
        license_label=item.license_label,
        source_kind=item.source_kind,
        acquisition_channel=artifact.acquisition_channel,
        resolved_url=artifact.resolved_url,
        sha256_hex=artifact.sha256_hex,
        byte_size=artifact.byte_size,
        verdict_code=committed_verdict(outcome),
        language=item.language,
        linked_documents=outcome.linked_documents,
        full_markdown=outcome.full_markdown or "",
        chunks=chunk_inputs(outcome),
    )


def outcome_record(
    item: PlannedSourceItem, note: OutcomeNote, artifact: StagedArtifact | None
) -> SourceOutcomeRecord:
    return SourceOutcomeRecord(
        canonical_id=item.canonical_id,
        title=item.title,
        authors=item.authors,
        source_kind=item.source_kind,
        outcome=note.outcome,
        reason_code=note.reason_code,
        detail=note.detail,
        publication_year=item.publication_year,
        doi=item.doi,
        isbn=item.isbn,
        arxiv_id=item.arxiv_id,
        license_label=item.license_label,
        language=item.language,
        acquisition_channel=None if artifact is None else artifact.acquisition_channel,
        resolved_url=None if artifact is None else artifact.resolved_url,
        sha256_hex=None if artifact is None else artifact.sha256_hex,
        byte_size=None if artifact is None else artifact.byte_size,
        verdict_code=note.verdict_code,
    )


def review_view(plan: AcquisitionPlan) -> ReviewPlanView:
    return ReviewPlanView(
        topic_slug=plan.topic_slug,
        items=tuple(
            ReviewItem(
                number=item.rank,
                title=item.title,
                role=item.role,
                included=item.included,
                semantic_score=item.semantic_score,
            )
            for item in plan.items
        ),
    )


def pack_view(summary: PackSummary) -> PackSummaryView:
    return PackSummaryView.model_validate(summary.model_dump())


def source_view(summary: SourceSummary) -> SourceView:
    return SourceView.model_validate(summary.model_dump())


def query_result(response: HybridQueryResponse) -> QueryResult:
    return QueryResult(
        topic_slug=response.topic_slug,
        retrieval_mode=response.retrieval_mode,
        hits=tuple(
            QueryHit(
                number=number,
                title=hit.source_title,
                heading_path=hit.heading_path,
                page_start=hit.page_start,
                score=hit.score,
                snippet=hit.snippet,
            )
            for number, hit in enumerate(response.hits, start=1)
        ),
    )
