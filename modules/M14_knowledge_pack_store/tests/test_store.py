import json
from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest
import sqlite_vec
from pydantic import ValidationError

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
    VECTOR_UNAVAILABLE_MESSAGE,
    ChunkInput,
    HybridQueryRequest,
    PackDeleteRefused,
    PackOpenRequest,
    PackStoreUnavailable,
    SourceCommitRecord,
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


class OtherDimensionsEngine(FakeEmbeddingEngine):
    @property
    @override
    def dimensions(self) -> int:
        return 8


class ZeroDimensionsEngine(FakeEmbeddingEngine):
    @property
    @override
    def dimensions(self) -> int:
        return 0


def _request(slug: str) -> PackOpenRequest:
    return PackOpenRequest(topic_slug=slug, canonical_title="t", brief_hash="b")


def _refuse_load(_connection: object) -> None:
    raise OSError("blocked")


def test_clean_url_handles_bad_ports_and_ipv6() -> None:
    assert clean_url("http://[::1]:8080/a.pdf?x=1") == "http://[::1]:8080/a.pdf"
    assert clean_url("http://u:p@example.org:notaport/a.pdf?q#f") == (
        "http://example.org:notaport/a.pdf"
    )
    assert clean_url("http://example.org:99999/a.pdf") == "http://example.org:99999/a.pdf"
    assert clean_url("https://[broken/a.pdf#x") == "https://[broken/a.pdf"


def test_writer_refuses_without_vector_extension(
    context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sqlite_vec, "load", _refuse_load)
    with (
        pytest.raises(PackStoreUnavailable, match=VECTOR_UNAVAILABLE_MESSAGE),
        open_pack_writer(context, _request("demo-novec"), FakeEmbeddingEngine()),
    ):
        pass
    assert not (context.paths.knowledge_bases_dir / "demo-novec").exists()


def test_reader_falls_back_without_vector_extension(
    context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_sample_pack(context, "demo-kw")
    monkeypatch.setattr(sqlite_vec, "load", _refuse_load)
    reader = open_pack_reader(context, "demo-kw", fake_factory)
    response = reader.search(HybridQueryRequest(query_text="hybrid search"))
    assert response.retrieval_mode == "keyword_only"


def test_writer_refuses_other_dimensions_and_cleans_failed_new_pack(
    context: RuntimeContext,
) -> None:
    write_sample_pack(context, "demo-dims")
    with (
        pytest.raises(PackStoreUnavailable, match="dimensions"),
        open_pack_writer(context, _request("demo-dims"), OtherDimensionsEngine()),
    ):
        pass
    with (
        pytest.raises(PackStoreUnavailable, match="at least 1"),
        open_pack_writer(context, _request("demo-zero"), ZeroDimensionsEngine()),
    ):
        pass
    assert not (context.paths.knowledge_bases_dir / "demo-zero").exists()


def test_records_reject_bad_numbers() -> None:
    with pytest.raises(ValidationError):
        ChunkInput(chunk_index=0, heading_path=(), page_start=0, page_end=None, text="x")
    with pytest.raises(ValidationError):
        ChunkInput(chunk_index=0, heading_path=(), page_start=None, page_end=-1, text="x")
    with pytest.raises(ValidationError):
        ChunkInput(chunk_index=0, heading_path=(), page_start=3, page_end=2, text="x")
    with pytest.raises(ValidationError):
        SourceOutcomeRecord(
            canonical_id=CanonicalSourceId("url:x"),
            title="x",
            authors=(),
            source_kind="book",
            outcome="failed",
            reason_code="r",
            detail="d",
            byte_size=-1,
        )
    with pytest.raises(ValidationError):
        HybridQueryRequest(query_text="x", top_k=0)


def test_corrupt_pack_is_unavailable_and_skipped(context: RuntimeContext) -> None:
    write_sample_pack(context, "demo-good")
    for slug, content in (("demo-empty", b""), ("demo-junk", b"not a database" * 100)):
        folder = context.paths.knowledge_bases_dir / slug
        folder.mkdir(parents=True)
        (folder / "index.sqlite").write_bytes(content)
        with pytest.raises(PackStoreUnavailable):
            open_pack_reader(context, slug, fake_factory)
    assert [item.topic_slug for item in list_packs(context)] == ["demo-good"]


def test_corrupt_pack_writer_is_unavailable_and_releases_file(context: RuntimeContext) -> None:
    folder = context.paths.knowledge_bases_dir / "demo-corrupt-w"
    folder.mkdir(parents=True)
    (folder / "index.sqlite").write_bytes(b"not a database" * 100)
    with (
        pytest.raises(PackStoreUnavailable),
        open_pack_writer(context, _request("demo-corrupt-w"), FakeEmbeddingEngine()),
    ):
        pass
    delete_pack(context, "demo-corrupt-w")
    assert not pack_exists(context, "demo-corrupt-w")


def test_corpus_front_matter_includes_doi_isbn_and_arxiv_id(context: RuntimeContext) -> None:
    record = SourceCommitRecord(
        canonical_id=CanonicalSourceId("doi:10.1000/fm"),
        title="Scholarly Export",
        authors=("Alice",),
        publication_year=2025,
        doi="10.1000/fm",
        isbn="9780123456789",
        arxiv_id="2510.21831",
        license_label="CC-BY-4.0",
        source_kind="academic_paper",
        acquisition_channel="open_link",
        resolved_url="https://example.org/fm.pdf",
        sha256_hex="ab" * 32,
        byte_size=42,
        verdict_code="VALID_EMBEDDED_TEXT",
        language="en",
        linked_documents=(),
        full_markdown="# Scholarly Export\n\nBody text.",
        chunks=(
            ChunkInput(chunk_index=0, heading_path=(), page_start=1, page_end=1, text="Body text."),
        ),
    )
    with open_pack_writer(context, _request("demo-frontmatter"), FakeEmbeddingEngine()) as writer:
        writer.commit_source(record)
        writer.seal()
    corpus_files = list(
        (context.paths.knowledge_bases_dir / "demo-frontmatter" / "corpus").glob("*.md")
    )
    assert len(corpus_files) == 1
    content = corpus_files[0].read_text(encoding="utf-8")
    assert 'doi: "10.1000/fm"' in content
    assert 'isbn: "9780123456789"' in content
    assert 'arxiv_id: "2510.21831"' in content
