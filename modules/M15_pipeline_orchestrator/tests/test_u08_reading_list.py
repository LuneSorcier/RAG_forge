from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest, SourceKind
from m04_embeddings.api import FakeEmbeddingEngine
from m05_query_planner.contracts import CanonicalWorkHint
from m06_harvest_core.contracts import DiscoveredCandidate
from m10_acquisition_planner.contracts import AcquisitionPlan, DownloadLink, PlannedSourceItem
from m14_knowledge_store.api import open_pack_writer, write_sample_pack
from m14_knowledge_store.contracts import PackOpenRequest, ReadingListEntry
from m15_pipeline.api import run_command
from m15_pipeline.contracts import (
    BuildCommand,
    BuildSummary,
    GetReadingListCommand,
    InspectResult,
    OperatorDecision,
    OperatorNotice,
    OperatorPrompt,
    PackNotFoundError,
    PipelineCommand,
    PipelineEvent,
    ReadingListView,
)
from m15_pipeline.reading_list import CanonicalHints, catalog_plan, hints_from_brief

BOOK_ISBN: str = "9781949183009"
LANDING_URL: str = "https://www.sociocracyforall.org/many-voices-one-song/"


class SkipPrompt(OperatorPrompt):
    def ask(self, notice: OperatorNotice) -> OperatorDecision:
        _ = notice
        return OperatorDecision(action="skip")


def _ignore(event: PipelineEvent) -> None:
    _ = event


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def _item(rank: int, canonical_id: str, title: str, kind: SourceKind) -> PlannedSourceItem:
    scheme, _, value = canonical_id.partition(":")
    return PlannedSourceItem(
        canonical_id=CanonicalSourceId(canonical_id),
        rank=rank,
        role="primary",
        included=True,
        source_kind=kind,
        title=title,
        authors=("Author",),
        publication_year=2018,
        doi=value if scheme == "doi" else None,
        isbn=value if scheme == "isbn" else None,
        arxiv_id=None,
        license_label=None,
        download_links=(DownloadLink(url="https://example.org/copy.pdf", channel="open_link"),),
        discovered_by_providers=("openalex",),
        language="en",
        language_from_record=True,
        cosine_score=0.7,
        llm_score=0.9,
        semantic_score=0.8,
        relevance_rationale="Scored relevant",
    )


def _plan(*items: PlannedSourceItem) -> AcquisitionPlan:
    return AcquisitionPlan(
        plan_version=1,
        topic_slug="canon-pack",
        canonical_title="Sociocracy",
        core_themes=("consent",),
        source_budget=5,
        reserve_budget=0,
        deduplicated_removed_count=0,
        ranking_mode="embedding_plus_llm",
        items=items,
    )


def _catalog(
    context: RuntimeContext, plan: AcquisitionPlan, hints: CanonicalHints
) -> tuple[ReadingListEntry, ...]:
    request = PackOpenRequest(
        topic_slug=plan.topic_slug, canonical_title=plan.canonical_title, brief_hash="b"
    )
    with open_pack_writer(context, request, FakeEmbeddingEngine()) as writer:
        catalog_plan(context, writer, plan, hints)
        return writer.reading_list()


def _read(context: RuntimeContext, topic_slug: str) -> ReadingListView:
    result = run_command(
        context, GetReadingListCommand(topic_slug=topic_slug), _ignore, SkipPrompt()
    )
    assert isinstance(result, ReadingListView)
    return result


def _hints() -> CanonicalHints:
    works = (
        CanonicalWorkHint(
            title="Many Voices One Song", authors=("Ted J. Rau",), rationale="Seminal handbook"
        ),
        CanonicalWorkHint(title="We the People", authors=("John Buck",), rationale="Core text"),
    )
    candidate = DiscoveredCandidate(
        provider_name="google_books",
        provider_priority_rank=1,
        source_kind="book",
        title="Many Voices One Song: Shared Power with Sociocracy",
        authors=(),
        publication_year=2018,
        doi=None,
        isbn=BOOK_ISBN,
        arxiv_id=None,
        landing_url=LANDING_URL,
        open_download_urls=(),
        abstract_or_snippet="",
        license_label=None,
        language="en",
        language_from_record=True,
    )
    return hints_from_brief(works, (candidate,))


def test_books_identified_papers_and_missing_canonical_works_are_cataloged(
    context: RuntimeContext,
) -> None:
    plan = _plan(
        _item(
            1,
            f"isbn:{BOOK_ISBN}",
            "Many Voices One Song: Shared Power with Sociocracy",
            "book",
        ),
        _item(2, "doi:10.1000/consent", "Consent Study", "academic_paper"),
        _item(3, "url:abc", "Some Blog", "web_page"),
        _item(4, "url:def", "Unidentified Preprint", "academic_paper"),
    )
    entries = _catalog(context, plan, _hints())
    assert [entry.title for entry in entries] == [
        "Many Voices One Song: Shared Power with Sociocracy",
        "Consent Study",
        "We the People",
    ]
    book, paper, missing = entries
    assert book.rationale == "Seminal handbook"
    assert f"https://search.worldcat.org/isbn/{BOOK_ISBN}" in book.lookup_links
    assert LANDING_URL in book.lookup_links
    assert paper.rationale == "Scored relevant"
    assert "https://doi.org/10.1000/consent" in paper.lookup_links
    assert missing.canonical_id.startswith("work:")
    assert missing.rationale == "Core text"
    assert missing.lookup_links
    assert {entry.status for entry in entries} == {"cataloged_full_text_needed"}


def test_cataloging_again_without_hints_keeps_the_richer_entries(context: RuntimeContext) -> None:
    title = "Many Voices One Song: Shared Power with Sociocracy"
    plan = _plan(_item(1, f"isbn:{BOOK_ISBN}", title, "book"))
    first = _catalog(context, plan, _hints())
    second = _catalog(context, plan, CanonicalHints())
    assert second == first


def test_demo_build_syncs_status_with_the_build_outcome(context: RuntimeContext) -> None:
    command = BuildCommand(prompt="Reading list demo", depth_profile="quick", demo="standard")
    summary = run_command(context.for_job("test"), command, _ignore, SkipPrompt())
    assert isinstance(summary, BuildSummary)
    result = _read(context, summary.topic_slug)
    statuses = [entry.status for entry in result.entries]
    assert statuses.count("full_text_indexed") == summary.sources_committed == 5
    assert statuses.count("cataloged_full_text_needed") == 1
    rendered = context.paths.knowledge_bases_dir / summary.topic_slug / "reading_list.md"
    assert "https://doi.org/10.5555/rag-forge-demo.1" in rendered.read_text(encoding="utf-8")


def test_review_plan_lists_canonical_sources_before_any_download(context: RuntimeContext) -> None:
    command = BuildCommand(
        prompt="Reading list review",
        depth_profile="quick",
        demo="standard",
        execution_mode="review_plan",
    )
    summary = run_command(context.for_job("test"), command, _ignore, SkipPrompt())
    assert isinstance(summary, BuildSummary)
    assert summary.status == "paused_for_review"
    entries = _read(context, summary.topic_slug).entries
    assert len(entries) == 6
    assert {entry.status for entry in entries} == {"cataloged_full_text_needed"}


def test_reading_list_result_is_also_an_inspection(context: RuntimeContext) -> None:
    write_sample_pack(context, "demo-empty-list")
    result = _read(context, "demo-empty-list")
    assert isinstance(result, InspectResult)
    assert result.topic_slug == "demo-empty-list"
    assert result.entries == ()


def test_reading_list_of_a_missing_pack_raises(context: RuntimeContext) -> None:
    with pytest.raises(PackNotFoundError):
        _read(context, "no-such-pack")
    with pytest.raises(PackNotFoundError):
        _read(context, "../outside")


def test_reading_list_command_is_chosen_by_kind() -> None:
    adapter: TypeAdapter[PipelineCommand] = TypeAdapter(PipelineCommand)
    command = adapter.validate_python({"kind": "reading_list", "topic_slug": "x"})
    assert isinstance(command, GetReadingListCommand)
