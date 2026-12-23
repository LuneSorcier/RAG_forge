import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Literal

import pytest
from pydantic import ValidationError

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m04_embeddings.api import FakeEmbeddingEngine
from m14_knowledge_store.api import open_pack_reader, open_pack_writer, write_sample_pack
from m14_knowledge_store.contracts import (
    ChunkInput,
    PackOpenRequest,
    ReadingListEntry,
    SourceCommitRecord,
    SourceOutcomeRecord,
)
from m14_knowledge_store.selftest.lab import fake_factory

PACK_SLUG: str = "demo-reading"
BOOK_ID: str = "isbn:9781949183009"
PAPER_ID: str = "doi:10.1000/consent"
WORLDCAT_LINK: str = "https://search.worldcat.org/isbn/9781949183009"


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        yield ctx


def _request(slug: str = PACK_SLUG) -> PackOpenRequest:
    return PackOpenRequest(topic_slug=slug, canonical_title="Sociocracy", brief_hash="b")


def _book_entry(title: str = "Many Voices One Song") -> ReadingListEntry:
    return ReadingListEntry(
        canonical_id=CanonicalSourceId(BOOK_ID),
        title=title,
        authors=("Ted J. Rau", "Jerry Koch-Gonzalez"),
        publication_year=2018,
        source_kind="book",
        isbn="9781949183009",
        doi=None,
        rationale="Seminal handbook",
        status="cataloged_full_text_needed",
        lookup_links=(WORLDCAT_LINK,),
    )


def _paper_entry() -> ReadingListEntry:
    return ReadingListEntry(
        canonical_id=CanonicalSourceId(PAPER_ID),
        title="Consent Governance",
        authors=(),
        publication_year=None,
        source_kind="academic_paper",
        isbn=None,
        doi="10.1000/consent",
        rationale="",
        status="full_text_indexed",
        lookup_links=(),
    )


def _outcome(
    outcome: Literal["skipped_unavailable", "deferred_human", "failed"],
) -> SourceOutcomeRecord:
    return SourceOutcomeRecord(
        canonical_id=CanonicalSourceId(BOOK_ID),
        title="Many Voices One Song",
        authors=("Ted J. Rau",),
        source_kind="book",
        outcome=outcome,
        reason_code="unavailable",
        detail="No open copy",
    )


def _local_commit() -> SourceCommitRecord:
    text = "Consent decision making in circles."
    return SourceCommitRecord(
        canonical_id=CanonicalSourceId(BOOK_ID),
        title="Many Voices One Song",
        authors=("Ted J. Rau",),
        publication_year=2018,
        doi=None,
        isbn="9781949183009",
        arxiv_id=None,
        license_label=None,
        source_kind="book",
        acquisition_channel="local_import",
        resolved_url="file:///many-voices.pdf",
        sha256_hex="ab" * 32,
        byte_size=42,
        verdict_code="VALID_EMBEDDED_TEXT",
        language="en",
        linked_documents=(),
        full_markdown=f"# Many Voices\n\n{text}",
        chunks=(ChunkInput(chunk_index=0, heading_path=(), page_start=1, page_end=1, text=text),),
    )


def _rendered_list(context: RuntimeContext) -> str:
    folder = context.paths.knowledge_bases_dir / PACK_SLUG
    return (folder / "reading_list.md").read_text(encoding="utf-8")


def test_reading_list_round_trips_in_insertion_order(context: RuntimeContext) -> None:
    with open_pack_writer(context, _request(), FakeEmbeddingEngine()) as writer:
        writer.upsert_reading_list((_book_entry(), _paper_entry()))
        writer.upsert_reading_list((_book_entry("Many Voices One Song, 2nd printing"),))
        assert [entry.canonical_id for entry in writer.reading_list()] == [BOOK_ID, PAPER_ID]
    view = open_pack_reader(context, PACK_SLUG, fake_factory).reading_list()
    assert view.topic_slug == PACK_SLUG
    assert view.entries == (_book_entry("Many Voices One Song, 2nd printing"), _paper_entry())


def test_reading_list_markdown_is_rendered_on_every_update(context: RuntimeContext) -> None:
    with open_pack_writer(context, _request(), FakeEmbeddingEngine()) as writer:
        writer.upsert_reading_list((_book_entry(),))
        first = _rendered_list(context)
        writer.upsert_reading_list((_book_entry(),))
        assert _rendered_list(context) == first
    assert "Many Voices One Song" in first
    assert "Ted J. Rau, Jerry Koch-Gonzalez" in first
    assert "9781949183009" in first
    assert "Seminal handbook" in first
    assert f"<{WORLDCAT_LINK}>" in first
    assert "Full-text needed" in first
    assert first.endswith("\n")


def test_sealing_a_pack_without_entries_still_renders_the_list(context: RuntimeContext) -> None:
    with open_pack_writer(context, _request(), FakeEmbeddingEngine()) as writer:
        writer.seal()
    assert "No canonical sources" in _rendered_list(context)


def test_markdown_neutralises_markup_in_untrusted_titles(context: RuntimeContext) -> None:
    hostile = _book_entry("Bad\n# Heading [click](javascript:alert) <script>x</script>")
    with open_pack_writer(context, _request(), FakeEmbeddingEngine()) as writer:
        writer.upsert_reading_list((hostile,))
    rendered = _rendered_list(context)
    assert "\n# Heading" not in rendered
    assert "<script>" not in rendered
    assert "[click](" not in rendered


@pytest.mark.parametrize("outcome", ["skipped_unavailable", "deferred_human", "failed"])
def test_local_import_commit_upgrades_source_and_entry(
    context: RuntimeContext, outcome: Literal["skipped_unavailable", "deferred_human", "failed"]
) -> None:
    with open_pack_writer(context, _request(), FakeEmbeddingEngine()) as writer:
        writer.upsert_reading_list((_book_entry(),))
        writer.record_outcome(_outcome(outcome))
        assert writer.reading_list()[0].status == "cataloged_full_text_needed"
        writer.commit_source(_local_commit())
        assert writer.reading_list()[0].status == "full_text_indexed"
    reader = open_pack_reader(context, PACK_SLUG, fake_factory)
    assert [(item.outcome, item.chunk_count) for item in reader.list_sources()] == [
        ("committed", 1)
    ]
    assert reader.get_manifest().sources[0].acquisition_channel == "local_import"
    assert reader.get_manifest().sources[0].reason_code is None
    assert "Full-text indexed" in _rendered_list(context)


def test_status_follows_the_source_outcome(context: RuntimeContext) -> None:
    with open_pack_writer(context, _request(), FakeEmbeddingEngine()) as writer:
        writer.commit_source(_local_commit())
        writer.upsert_reading_list((_book_entry(),))
        assert writer.reading_list()[0].status == "full_text_indexed"
        writer.record_outcome(_outcome("failed"))
        assert writer.reading_list()[0].status == "cataloged_full_text_needed"


def test_packs_from_before_the_reading_list_still_open(context: RuntimeContext) -> None:
    write_sample_pack(context, PACK_SLUG)
    database_file = context.paths.knowledge_bases_dir / PACK_SLUG / "index.sqlite"
    connection = sqlite3.connect(database_file)
    connection.execute("DROP TABLE canonical_bibliography")
    connection.commit()
    connection.close()
    reader = open_pack_reader(context, PACK_SLUG, fake_factory)
    assert reader.reading_list().entries == ()
    with open_pack_writer(context, _request(), FakeEmbeddingEngine()) as writer:
        writer.upsert_reading_list((_book_entry(),))
        assert len(writer.committed_ids()) == 3
    assert [entry.canonical_id for entry in reader.reading_list().entries] == [BOOK_ID]


@pytest.mark.parametrize(
    "link", ["javascript:alert(1)", "file:///etc/passwd", "https://a.example/<b>", "https://a b"]
)
def test_lookup_links_must_be_plain_web_addresses(link: str) -> None:
    fields = _book_entry().model_dump() | {"lookup_links": (link,)}
    with pytest.raises(ValidationError):
        ReadingListEntry.model_validate(fields)
