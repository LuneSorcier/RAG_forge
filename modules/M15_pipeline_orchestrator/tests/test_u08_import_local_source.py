import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m04_embeddings.api import FakeEmbeddingEngine
from m14_knowledge_store.api import open_pack_writer
from m14_knowledge_store.contracts import PackOpenRequest
from m15_pipeline.contracts import BuildSummary, ImportLocalSourceCommand
from m15_pipeline.demo.pdf import build_text_pdf
from m15_pipeline.selftest.import_lab import (
    IMPORT_PACK_SLUG,
    LISTED_BOOK_ID,
    ImportRun,
    import_pack_reader,
    run_import_command,
    seed_import_pack,
)

SENTENCE: str = "Circles decide by consent and link to each other through double links. "


@pytest.fixture
def seeded_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    root = tmp_path / "app"
    root.mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as opened:
        seed_import_pack(opened)
        yield opened


def _import(
    context: RuntimeContext, command: ImportLocalSourceCommand
) -> tuple[BuildSummary, ImportRun]:
    run = run_import_command(context, command)
    assert isinstance(run.result, BuildSummary)
    assert run.files_left_in_staging == 0
    assert run.peak_staged_files <= 1
    return run.result, run


def _write_epub(target: Path) -> None:
    container = (
        '<?xml version="1.0"?><container version="1.0" '
        'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
        '<rootfile full-path="book.opf" media-type="application/oebps-package+xml"/>'
        "</rootfiles></container>"
    )
    package = (
        '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
        'unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        '<dc:identifier id="uid">b</dc:identifier><dc:title>Circles</dc:title>'
        "<dc:language>en</dc:language></metadata><manifest>"
        '<item id="one" href="one.xhtml" media-type="application/xhtml+xml"/></manifest>'
        '<spine><itemref idref="one"/></spine></package>'
    )
    page = (
        '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>C</title>'
        f"</head><body><h1>Circles</h1><p>{SENTENCE * 12}</p></body></html>"
    )
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", container)
        archive.writestr("book.opf", package)
        archive.writestr("one.xhtml", page)


def _write_pdf(target: Path) -> None:
    target.write_bytes(build_text_pdf((SENTENCE * 12,)))


def _write_text(target: Path) -> None:
    target.write_text(f"# Circles\n\n{SENTENCE * 12}\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("file_name", "write_file"),
    [
        ("Many Voices.pdf", _write_pdf),
        ("many.EPUB", _write_epub),
        ("many.md", _write_text),
        ("many.txt", _write_text),
    ],
)
def test_attached_file_turns_the_reading_list_entry_into_full_text(
    seeded_context: RuntimeContext,
    tmp_path: Path,
    file_name: str,
    write_file: Callable[[Path], None],
) -> None:
    original = tmp_path / file_name
    write_file(original)
    before = original.read_bytes()
    command = ImportLocalSourceCommand(
        topic_slug=IMPORT_PACK_SLUG,
        file_path=original,
        canonical_id=CanonicalSourceId(LISTED_BOOK_ID),
    )
    summary, run = _import(seeded_context, command)
    assert (summary.status, summary.sources_committed) == ("completed", 1), summary.failure_message
    assert run.peak_staged_files == 1
    assert run.events[-1].staging_files_active == 0
    assert original.read_bytes() == before
    reader = import_pack_reader(seeded_context)
    source = reader.get_manifest().sources[0]
    assert (source.canonical_id, source.outcome) == (LISTED_BOOK_ID, "committed")
    assert source.acquisition_channel == "local_import"
    assert (source.title, source.publication_year) == ("Many Voices One Song", 2018)
    assert source.license_label == "All rights reserved"
    assert source.resolved_url is not None
    assert str(tmp_path) not in source.resolved_url
    assert tmp_path.as_posix() not in source.resolved_url
    entry = reader.reading_list().entries[0]
    assert (entry.status, entry.rationale) == ("full_text_indexed", "Seminal handbook")
    assert reader.summary().sealed


def test_isbn_finds_the_existing_entry(seeded_context: RuntimeContext, tmp_path: Path) -> None:
    original = tmp_path / "copy.pdf"
    _write_pdf(original)
    command = ImportLocalSourceCommand(
        topic_slug=IMPORT_PACK_SLUG, file_path=original, isbn="1-949183-00-9"
    )
    summary, _ = _import(seeded_context, command)
    assert summary.status == "completed"
    entries = import_pack_reader(seeded_context).reading_list().entries
    assert [(entry.canonical_id, entry.status) for entry in entries] == [
        (LISTED_BOOK_ID, "full_text_indexed")
    ]


@pytest.mark.parametrize(
    ("listed_title", "expected"),
    [("Bad\nTitle\tWithControl", "Bad Title WithControl"), ("\n\t", LISTED_BOOK_ID)],
)
def test_control_characters_in_a_listed_work_do_not_stop_the_import(
    seeded_context: RuntimeContext, tmp_path: Path, listed_title: str, expected: str
) -> None:
    listed = import_pack_reader(seeded_context).reading_list().entries[0]
    messy = listed.model_copy(update={"title": listed_title, "authors": ("Ted\nRau", "\t")})
    request = PackOpenRequest(
        topic_slug=IMPORT_PACK_SLUG, canonical_title="Sociocracy", brief_hash="b"
    )
    with open_pack_writer(seeded_context, request, FakeEmbeddingEngine()) as writer:
        writer.upsert_reading_list((messy,))
    original = tmp_path / "copy.md"
    _write_text(original)
    command = ImportLocalSourceCommand(
        topic_slug=IMPORT_PACK_SLUG,
        file_path=original,
        canonical_id=CanonicalSourceId(LISTED_BOOK_ID),
    )
    summary, _ = _import(seeded_context, command)
    assert summary.status == "completed", summary.failure_message
    entry = import_pack_reader(seeded_context).reading_list().entries[0]
    assert (entry.title, entry.authors) == (expected, ("Ted Rau",))
    assert entry.status == "full_text_indexed"


def test_new_work_is_added_to_the_reading_list(
    seeded_context: RuntimeContext, tmp_path: Path
) -> None:
    original = tmp_path / "we-the-people.md"
    _write_text(original)
    command = ImportLocalSourceCommand(
        topic_slug=IMPORT_PACK_SLUG,
        file_path=original,
        title="We the People",
        authors=("John Buck",),
        doi="https://doi.org/10.1000/WTP",
        source_kind="book",
    )
    summary, _ = _import(seeded_context, command)
    assert summary.status == "completed"
    entry = import_pack_reader(seeded_context).reading_list().entries[1]
    assert (entry.canonical_id, entry.title) == ("doi:10.1000/wtp", "We the People")
    assert (entry.authors, entry.status) == (("John Buck",), "full_text_indexed")
    assert "https://doi.org/10.1000/wtp" in entry.lookup_links


def test_file_without_metadata_gets_a_content_identity(
    seeded_context: RuntimeContext, tmp_path: Path
) -> None:
    original = tmp_path / "field notes.txt"
    _write_text(original)
    command = ImportLocalSourceCommand(topic_slug=IMPORT_PACK_SLUG, file_path=original)
    assert _import(seeded_context, command)[0].status == "completed"
    assert _import(seeded_context, command)[0].status == "completed"
    entries = import_pack_reader(seeded_context).reading_list().entries
    assert len(entries) == 2
    assert entries[1].canonical_id.startswith("file:")
    assert entries[1].title == "field notes"
