import re
import sqlite3
from collections.abc import Sequence
from types import MappingProxyType

from m14_knowledge_store.contracts import ReadingListEntry, ReadingListStatus
from m14_knowledge_store.records import parse_text_tuple, text_tuple_json
from m14_knowledge_store.schema import bibliography_rows, has_bibliography, upsert_bibliography_row

READING_LIST_FILE: str = "reading_list.md"
EMPTY_LIST_TEXT: str = "No canonical sources have been cataloged for this pack yet."
MARKUP_PATTERN: re.Pattern[str] = re.compile(r"([\\`*_{}\[\]<>#|~])")
STATUS_LABELS: MappingProxyType[ReadingListStatus, str] = MappingProxyType(
    {
        "full_text_indexed": "Full-text indexed",
        "cataloged_full_text_needed": "Cataloged — Full-text needed",
    }
)


def _entry_from_row(row: dict[str, object]) -> ReadingListEntry:
    fields = dict(row)
    fields["authors"] = parse_text_tuple(row["authors"])
    fields["lookup_links"] = parse_text_tuple(row["lookup_links"])
    return ReadingListEntry.model_validate(fields)


def read_entries(connection: sqlite3.Connection) -> tuple[ReadingListEntry, ...]:
    if not has_bibliography(connection):
        return ()
    return tuple(_entry_from_row(row) for row in bibliography_rows(connection))


def upsert_entries(connection: sqlite3.Connection, entries: Sequence[ReadingListEntry]) -> None:
    for entry in entries:
        values: dict[str, object] = entry.model_dump()
        values["authors"] = text_tuple_json(entry.authors)
        values["lookup_links"] = text_tuple_json(entry.lookup_links)
        upsert_bibliography_row(connection, values)


def _plain(text: str) -> str:
    return MARKUP_PATTERN.sub(r"\\\1", " ".join(text.split()))


def _entry_lines(number: int, entry: ReadingListEntry) -> list[str]:
    facts: tuple[tuple[str, str], ...] = (
        ("Status", STATUS_LABELS[entry.status]),
        ("Authors", _plain(", ".join(entry.authors))),
        ("Year", "" if entry.publication_year is None else str(entry.publication_year)),
        ("Kind", entry.source_kind.replace("_", " ")),
        ("ISBN", _plain(entry.isbn or "")),
        ("DOI", _plain(entry.doi or "")),
        ("Canonical identity", _plain(entry.canonical_id)),
        ("Why it matters", _plain(entry.rationale)),
    )
    lines = [f"## {number}. {_plain(entry.title)}", ""]
    lines.extend(f"- {label}: {value}" for label, value in facts if value)
    if entry.lookup_links:
        lines.append("- Where to find it:")
        lines.extend(f"  - <{link}>" for link in entry.lookup_links)
    lines.append("")
    return lines


def render_reading_list(canonical_title: str, entries: Sequence[ReadingListEntry]) -> str:
    indexed = sum(1 for entry in entries if entry.status == "full_text_indexed")
    lines = [f"# Canonical Reading List: {_plain(canonical_title)}", ""]
    if not entries:
        return "\n".join((*lines, EMPTY_LIST_TEXT, ""))
    lines.extend(
        (f"{indexed} of {len(entries)} canonical sources are indexed with their full text.", "")
    )
    for number, entry in enumerate(entries, start=1):
        lines.extend(_entry_lines(number, entry))
    return "\n".join(lines)
