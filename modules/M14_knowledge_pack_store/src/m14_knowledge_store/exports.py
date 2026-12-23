import json
import os
import sqlite3
from collections import Counter
from pathlib import Path

from m14_knowledge_store.bibliography import (
    READING_LIST_FILE,
    read_entries,
    render_reading_list,
)
from m14_knowledge_store.contracts import (
    PACK_FORMAT_VERSION,
    ProvenanceCounts,
    ProvenanceManifest,
)
from m14_knowledge_store.records import (
    CORPUS_FOLDER,
    ledger_row,
    parse_text_tuple,
    provenance_entry,
)
from m14_knowledge_store.schema import chunk_rows, read_meta, source_rows

MANIFEST_FILE: str = "source_provenance_manifest.json"
LEDGER_FILE: str = "chunks.jsonl"
PLAN_FILE: str = "acquisition_plan.json"
TEMP_SUFFIX: str = ".tmp"
FRONT_MATTER_KEYS: tuple[str, ...] = (
    "canonical_id",
    "title",
    "authors",
    "publication_year",
    "doi",
    "isbn",
    "arxiv_id",
    "license_label",
    "source_kind",
    "language",
    "resolved_url",
    "sha256_hex",
    "linked_documents",
)
TUPLE_KEYS: frozenset[str] = frozenset({"authors", "linked_documents"})


def write_atomically(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}{TEMP_SUFFIX}")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(target)


def build_manifest(connection: sqlite3.Connection) -> ProvenanceManifest:
    meta = read_meta(connection)
    entries = tuple(provenance_entry(row) for row in source_rows(connection))
    tally = Counter(entry.outcome for entry in entries)
    counts = ProvenanceCounts(
        committed=tally["committed"],
        rejected=tally["rejected"],
        skipped_unavailable=tally["skipped_unavailable"],
        deferred_human=tally["deferred_human"],
        failed=tally["failed"],
    )
    return ProvenanceManifest(
        pack_format_version=PACK_FORMAT_VERSION,
        topic_slug=meta["topic_slug"],
        canonical_title=meta["canonical_title"],
        brief_hash=meta["brief_hash"],
        embedding_model=meta["embedding_model"],
        embedding_dimensions=int(meta["embedding_dimensions"]),
        created_utc=meta["created_utc"],
        sealed_utc=meta.get("sealed_utc"),
        counts=counts,
        sources=entries,
    )


def front_matter_value(key: str, raw: object) -> str:
    if key in TUPLE_KEYS:
        return json.dumps(list(parse_text_tuple(raw)), ensure_ascii=False)
    return json.dumps(raw, ensure_ascii=False)


def corpus_document(row: dict[str, object], markdown: str) -> str:
    lines = ["---"]
    lines.extend(f"{key}: {front_matter_value(key, row[key])}" for key in FRONT_MATTER_KEYS)
    lines.extend(("---", "", markdown.rstrip("\n"), ""))
    return "\n".join(lines)


def _write_corpus(connection: sqlite3.Connection, pack_dir: Path) -> None:
    markdown_by_id = {
        str(cid): str(text)
        for cid, text in connection.execute("SELECT canonical_id, text FROM source_markdown")
    }
    wanted: set[str] = set()
    for row in source_rows(connection):
        corpus_file = row["corpus_file"]
        if row["outcome"] != "committed" or corpus_file is None:
            continue
        wanted.add(str(corpus_file))
        markdown = markdown_by_id.get(str(row["canonical_id"]), "")
        write_atomically(pack_dir / str(corpus_file), corpus_document(row, markdown))
    corpus_dir = pack_dir / CORPUS_FOLDER
    if corpus_dir.is_dir():
        for stale in corpus_dir.iterdir():
            if f"{CORPUS_FOLDER}/{stale.name}" not in wanted:
                stale.unlink()


def _write_ledger(connection: sqlite3.Connection, pack_dir: Path) -> None:
    lines = [ledger_row(row).model_dump_json() + "\n" for row in chunk_rows(connection)]
    write_atomically(pack_dir / LEDGER_FILE, "".join(lines))


def _write_plan(connection: sqlite3.Connection, pack_dir: Path) -> None:
    row = connection.execute("SELECT text FROM plan WHERE id = 1").fetchone()
    if row is not None:
        write_atomically(pack_dir / PLAN_FILE, str(row[0]))


def _write_reading_list(connection: sqlite3.Connection, pack_dir: Path) -> None:
    title = read_meta(connection)["canonical_title"]
    text = render_reading_list(title, read_entries(connection))
    write_atomically(pack_dir / READING_LIST_FILE, text)


def write_exports(connection: sqlite3.Connection, pack_dir: Path) -> None:
    _write_corpus(connection, pack_dir)
    _write_ledger(connection, pack_dir)
    _write_plan(connection, pack_dir)
    _write_reading_list(connection, pack_dir)
    manifest = build_manifest(connection)
    write_atomically(pack_dir / MANIFEST_FILE, manifest.model_dump_json(indent=2) + "\n")
