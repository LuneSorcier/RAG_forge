import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m04_embeddings.api import FakeEmbeddingEngine
from m14_knowledge_store.api import (
    check_sqlite_capabilities,
    delete_pack,
    list_packs,
    open_pack_reader,
    open_pack_writer,
    pack_exists,
    write_sample_pack,
)
from m14_knowledge_store.contracts import (
    HybridQueryRequest,
    PackDeleteRefused,
    PackOpenRequest,
    SourceOutcomeRecord,
)
from m14_knowledge_store.records import clean_url, corpus_file_for
from m14_knowledge_store.selftest.lab import fake_factory


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        yield ctx


def test_capabilities_are_available() -> None:
    capabilities = check_sqlite_capabilities()
    assert capabilities.fts5_available
    assert capabilities.vec_available


def test_sample_pack_round_trip(context: RuntimeContext) -> None:
    summary = write_sample_pack(context, "demo-sample")
    assert summary.source_count == 3
    assert summary.chunk_count == 27
    assert summary.sealed
    assert pack_exists(context, "demo-sample")
    assert [item.topic_slug for item in list_packs(context)] == ["demo-sample"]
    reader = open_pack_reader(context, "demo-sample", fake_factory)
    response = reader.search(HybridQueryRequest(query_text="hybrid search", top_k=3))
    assert response.retrieval_mode == "hybrid"
    assert len(response.hits) == 3
    assert response.hits[0].source_title == "Sample Source B"
    outcomes = {item.outcome for item in reader.list_sources()}
    assert outcomes == {"committed", "rejected"}
    markdown = reader.get_source_markdown(CanonicalSourceId("url:sampleb000000000"))
    assert markdown is not None
    assert markdown.startswith("# Sample Source B")


def test_writer_resume_reports_ids_and_plan(context: RuntimeContext) -> None:
    write_sample_pack(context, "demo-resume")
    request = PackOpenRequest(
        topic_slug="demo-resume", canonical_title="t", brief_hash="b", execution_mode="review_plan"
    )
    with open_pack_writer(context, request, FakeEmbeddingEngine()) as writer:
        assert len(writer.committed_ids()) == 3
        assert len(writer.recorded_outcomes()) == 4
        assert writer.load_plan_text() is not None
        writer.record_outcome(
            SourceOutcomeRecord(
                canonical_id=CanonicalSourceId("url:extra"),
                title="Extra",
                authors=(),
                source_kind="book",
                outcome="skipped_unavailable",
                reason_code="unavailable",
                detail="gone",
            )
        )
    manifest = open_pack_reader(context, "demo-resume", fake_factory).get_manifest()
    assert manifest.counts.skipped_unavailable == 1
    assert manifest.sealed_utc is None


def test_delete_refuses_non_demo_pack(context: RuntimeContext) -> None:
    write_sample_pack(context, "real-topic")
    with pytest.raises(PackDeleteRefused):
        delete_pack(context, "real-topic")
    write_sample_pack(context, "demo-gone")
    delete_pack(context, "demo-gone")
    assert not pack_exists(context, "demo-gone")


def test_chunk_ledger_lines_are_json(context: RuntimeContext) -> None:
    write_sample_pack(context, "demo-ledger")
    ledger = context.paths.knowledge_bases_dir / "demo-ledger" / "chunks.jsonl"
    rows = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 27
    assert set(rows[0]) >= {"chunk_id", "canonical_id", "heading_path", "token_count"}


def test_clean_url_strips_query_fragment_and_credentials() -> None:
    cleaned = clean_url("https://user:pw@Example.org:8080/a/b.pdf?token=1#x")
    assert cleaned == "https://example.org:8080/a/b.pdf"
    assert clean_url(None) is None


def test_corpus_file_name_is_file_safe() -> None:
    name = corpus_file_for("Hybrid Search: A Survey", "doi:10.1/x")
    assert name.startswith("corpus/hybrid-search-a-survey-")
    assert name.endswith(".md")
