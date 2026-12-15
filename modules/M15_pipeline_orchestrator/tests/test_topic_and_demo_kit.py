import math

import pytest

from m02_runtime.contracts import CanonicalSourceId
from m04_embeddings.api import FakeEmbeddingEngine
from m05_query_planner.contracts import BriefDraft
from m10_acquisition_planner.contracts import (
    AcquisitionPlan,
    DownloadLink,
    PlannedSourceItem,
    ScoreBatch,
)
from m15_pipeline.demo.answers import brief_draft_answer, score_batch_answers
from m15_pipeline.demo.content import DEMO_THEMES, DEMO_TITLE, standard_sources
from m15_pipeline.demo.kit import DemoKit
from m15_pipeline.demo.pdf import build_text_pdf
from m15_pipeline.topic_check import check_topic, topic_query_text, topic_relevance


def _cosine(left: tuple[float, ...], right: tuple[float, ...]) -> float:
    norms = math.sqrt(sum(value * value for value in left)) * math.sqrt(
        sum(value * value for value in right)
    )
    return sum(a * b for a, b in zip(left, right, strict=True)) / norms


def test_topic_check_accepts_matching_text_and_rejects_other_text() -> None:
    engine = FakeEmbeddingEngine()
    query = topic_query_text(DEMO_TITLE, DEMO_THEMES)
    matching = check_topic(engine, query, ("Offline hybrid RAG uses hybrid search.",), 0.3)
    other = check_topic(engine, query, ("Slow cooked tomato sauce with basil.",), 0.3)
    assert matching.passed
    assert not other.passed


def test_topic_check_samples_five_evenly_spaced_chunks_and_averages_top_two() -> None:
    engine = FakeEmbeddingEngine()
    query = topic_query_text(DEMO_TITLE, DEMO_THEMES)
    front_matter = "copyright preface table of contents"
    on_topic = "Offline hybrid RAG uses hybrid search for retrieval augmented generation."
    appendix = "appendix index references"
    chunks = (
        front_matter,
        front_matter,
        front_matter,
        front_matter,
        on_topic,
        appendix,
        appendix,
        appendix,
        appendix,
        on_topic,
    )
    assert topic_relevance(engine, query, chunks) >= 0.50
    assert topic_relevance(engine, query, ()) == 0.0
    assert topic_relevance(engine, query, (on_topic,)) == pytest.approx(
        topic_relevance(engine, query, (on_topic, on_topic))
    )


def test_demo_pdf_has_the_markers_the_integrity_check_needs() -> None:
    document = build_text_pdf(("First page text (with brackets)", "Second page"))
    assert document.startswith(b"%PDF-1.4")
    assert b"startxref" in document
    assert b"%%EOF" in document[-1024:]
    assert b"/Count 2" in document


def test_demo_candidates_rank_in_kit_order() -> None:
    engine = FakeEmbeddingEngine()
    query_vector = engine.embed((topic_query_text(DEMO_TITLE, DEMO_THEMES),), "query").vectors[0]
    sources = standard_sources()
    texts = tuple(f"{source.title}\n{source.snippet}" for source in sources)
    cosines = [_cosine(query_vector, vector) for vector in engine.embed(texts, "passage").vectors]
    assert cosines == sorted(cosines, reverse=True)
    assert len(set(cosines)) == len(cosines)


def test_demo_answers_are_valid_ai_replies() -> None:
    draft = BriefDraft.model_validate_json(brief_draft_answer())
    scores = ScoreBatch.model_validate_json(score_batch_answers(6, 6)[0])
    assert draft.language_order == ("en",)
    assert [entry.number for entry in scores.scores] == [1, 2, 3, 4, 5, 6]
    assert scores.scores[0].score > scores.scores[-1].score


def _plan_with_link(url: str) -> AcquisitionPlan:
    item = PlannedSourceItem(
        canonical_id=CanonicalSourceId("doi:10.5555/rag-forge-demo.1"),
        rank=1,
        role="primary",
        included=True,
        source_kind="academic_paper",
        title="Demo",
        authors=(),
        publication_year=None,
        doi=None,
        isbn=None,
        arxiv_id=None,
        license_label=None,
        download_links=(DownloadLink(url=url, channel="open_link"),),
        discovered_by_providers=("demo-kit",),
        language="en",
        language_from_record=True,
        cosine_score=0.5,
        llm_score=None,
        semantic_score=0.5,
        relevance_rationale="demo",
    )
    return AcquisitionPlan(
        plan_version=1,
        topic_slug="demo-x",
        canonical_title="Demo",
        core_themes=(),
        source_budget=1,
        reserve_budget=0,
        deduplicated_removed_count=0,
        ranking_mode="embedding_only",
        items=(item,),
    )


def test_demo_links_follow_the_new_file_server_port() -> None:
    kit = DemoKit(port=40001, engine=FakeEmbeddingEngine())
    moved = kit.rebind(_plan_with_link("http://127.0.0.1:39999/demo-kit/source-1.pdf"))
    kept = kit.rebind(_plan_with_link("https://example.org/paper.pdf"))
    assert moved.items[0].download_links[0].url == "http://127.0.0.1:40001/demo-kit/source-1.pdf"
    assert kept.items[0].download_links[0].url == "https://example.org/paper.pdf"


def test_demo_answers_split_into_descending_batches() -> None:
    batches = [ScoreBatch.model_validate_json(raw) for raw in score_batch_answers(6, 4)]
    assert [[entry.number for entry in batch.scores] for batch in batches] == [[1, 2, 3, 4], [1, 2]]
    flat = [entry.score for batch in batches for entry in batch.scores]
    assert flat == sorted(flat, reverse=True)
