from collections.abc import Callable
from dataclasses import dataclass

from m02_runtime.contracts import CanonicalSourceId, LanguageCode, SourceKind
from m14_knowledge_store.contracts import (
    PackReader,
    ProvenanceSourceEntry,
    ReadingListEntry,
)
from m15_pipeline.contracts import ImportLocalSourceCommand
from m15_pipeline.local_file import LocalImportError
from m15_pipeline.lookup_links import WorkIdentity, lookup_links, valid_doi, valid_isbn

IMPORT_RATIONALE: str = "Attached by the operator from a local file"
CONTENT_ID_LENGTH: int = 16
DEFAULT_KIND: SourceKind = "book"


@dataclass(frozen=True)
class KnownWorks:
    entries: tuple[ReadingListEntry, ...]
    sources: tuple[ProvenanceSourceEntry, ...]


@dataclass(frozen=True)
class ImportedWork:
    entry: ReadingListEntry
    arxiv_id: str | None
    license_label: str | None
    language: LanguageCode | None


@dataclass(frozen=True)
class RequestedIds:
    canonical_id: CanonicalSourceId | None
    doi: str | None
    isbn: str | None


def known_works(reader: PackReader) -> KnownWorks:
    return KnownWorks(entries=reader.reading_list().entries, sources=reader.get_manifest().sources)


def _checked(
    raw: str | None, label: str, validate: Callable[[str | None], str | None]
) -> str | None:
    if raw is None or not raw.strip():
        return None
    value = validate(raw)
    if value is None:
        raise LocalImportError.bad_identifier(label)
    return value


def requested_ids(command: ImportLocalSourceCommand) -> RequestedIds:
    return RequestedIds(
        canonical_id=command.canonical_id,
        doi=_checked(command.doi, "DOI", valid_doi),
        isbn=_checked(command.isbn, "ISBN", valid_isbn),
    )


def _known_id(ids: RequestedIds, known: KnownWorks) -> CanonicalSourceId | None:
    if ids.canonical_id is not None:
        return ids.canonical_id
    works: tuple[ReadingListEntry | ProvenanceSourceEntry, ...] = (*known.entries, *known.sources)
    for work in works:
        same_doi = ids.doi is not None and valid_doi(work.doi) == ids.doi
        same_isbn = ids.isbn is not None and valid_isbn(work.isbn) == ids.isbn
        if same_doi or same_isbn:
            return work.canonical_id
    return None


def _fresh_id(ids: RequestedIds, sha256_hex: str) -> CanonicalSourceId:
    if ids.doi is not None:
        return CanonicalSourceId(f"doi:{ids.doi}")
    if ids.isbn is not None:
        return CanonicalSourceId(f"isbn:{ids.isbn}")
    return CanonicalSourceId(f"file:{sha256_hex[:CONTENT_ID_LENGTH]}")


def _printable(text: str) -> str:
    spaced = "".join(char if char.isprintable() else " " for char in text)
    return " ".join(spaced.split())


def _printable_names(names: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(name for raw in names if (name := _printable(raw)))


def _blank_entry(
    canonical_id: CanonicalSourceId, source: ProvenanceSourceEntry | None, file_stem: str
) -> ReadingListEntry:
    return ReadingListEntry(
        canonical_id=canonical_id,
        title=(source.title if source else "") or _printable(file_stem) or canonical_id,
        authors=source.authors if source else (),
        publication_year=source.publication_year if source else None,
        source_kind=source.source_kind if source else DEFAULT_KIND,
        isbn=source.isbn if source else None,
        doi=source.doi if source else None,
        rationale=IMPORT_RATIONALE,
        status="full_text_indexed",
        lookup_links=(),
    )


def _merged_entry(
    listed: ReadingListEntry, command: ImportLocalSourceCommand, ids: RequestedIds
) -> ReadingListEntry:
    listed_title = _printable(listed.title) or listed.canonical_id
    identity = WorkIdentity(
        title=_printable(command.title or "") or listed_title,
        source_kind=command.source_kind or listed.source_kind,
        authors=_printable_names(command.authors) or _printable_names(listed.authors),
        isbn=ids.isbn or listed.isbn,
        doi=ids.doi or listed.doi,
        urls=listed.lookup_links,
    )
    return listed.model_copy(
        update={
            "title": identity.title,
            "authors": identity.authors,
            "source_kind": identity.source_kind,
            "isbn": identity.isbn,
            "doi": identity.doi,
            "status": "full_text_indexed",
            "lookup_links": lookup_links(identity),
        }
    )


def resolve_work(
    command: ImportLocalSourceCommand, known: KnownWorks, sha256_hex: str, file_stem: str
) -> ImportedWork:
    ids = requested_ids(command)
    canonical_id = _known_id(ids, known) or _fresh_id(ids, sha256_hex)
    listed = next((item for item in known.entries if item.canonical_id == canonical_id), None)
    source = next((item for item in known.sources if item.canonical_id == canonical_id), None)
    base = listed or _blank_entry(canonical_id, source, file_stem)
    return ImportedWork(
        entry=_merged_entry(base, command, ids),
        arxiv_id=source.arxiv_id if source else None,
        license_label=source.license_label if source else None,
        language=source.language if source else None,
    )
