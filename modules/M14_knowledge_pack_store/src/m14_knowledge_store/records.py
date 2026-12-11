import hashlib
import json
from datetime import datetime
from urllib.parse import urlsplit, urlunsplit

from m02_runtime.api import slugify
from m02_runtime.contracts import CanonicalSourceId
from m14_knowledge_store.contracts import (
    ChunkLedgerRow,
    ProvenanceSourceEntry,
    SourceCommitRecord,
    SourceOutcomeRecord,
)

CORPUS_FOLDER: str = "corpus"
TITLE_SLUG_LENGTH: int = 40
ID_HASH_LENGTH: int = 8


def utc_stamp(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def clean_url(url: str | None) -> str | None:
    if url is None:
        return None
    try:
        parts = urlsplit(url.strip())
        host = parts.hostname or ""
        port = parts.port
    except ValueError:
        return _fallback_url(url.strip())
    shown_host = f"[{host}]" if ":" in host else host
    netloc = f"{shown_host}:{port}" if port is not None else shown_host
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def _fallback_url(url: str) -> str:
    base = url.split("#", 1)[0].split("?", 1)[0]
    scheme, separator, rest = base.partition("://")
    if not separator:
        return base
    authority, slash, path = rest.partition("/")
    host = authority.rsplit("@", 1)[-1].lower()
    return f"{scheme.lower()}://{host}{slash}{path}"


def corpus_file_for(title: str, canonical_id: str) -> str:
    id_hash = hashlib.sha256(canonical_id.encode("utf-8")).hexdigest()[:ID_HASH_LENGTH]
    name = f"{slugify(title)[:TITLE_SLUG_LENGTH]}-{id_hash}"
    return f"{CORPUS_FOLDER}/{name}.md"


def chunk_id_for(canonical_id: str, chunk_index: int) -> str:
    return f"{canonical_id}#{chunk_index}"


def text_tuple_json(values: tuple[str, ...]) -> str:
    return json.dumps(list(values), ensure_ascii=False)


def parse_text_tuple(raw: object) -> tuple[str, ...]:
    if raw is None:
        return ()
    loaded = json.loads(str(raw))
    return tuple(str(item) for item in loaded) if isinstance(loaded, list) else ()


def committed_source_values(
    record: SourceCommitRecord, corpus_file: str, recorded_utc: str
) -> dict[str, object]:
    values = record.model_dump(exclude={"full_markdown", "chunks", "linked_documents"})
    values.update(
        authors=text_tuple_json(record.authors),
        linked_documents=text_tuple_json(record.linked_documents),
        resolved_url=clean_url(record.resolved_url),
        outcome="committed",
        reason_code=None,
        chunk_count=len(record.chunks),
        corpus_file=corpus_file,
        recorded_utc=recorded_utc,
    )
    return values


def outcome_source_values(record: SourceOutcomeRecord, recorded_utc: str) -> dict[str, object]:
    values = record.model_dump(exclude={"detail"})
    values.update(
        authors=text_tuple_json(record.authors),
        linked_documents=text_tuple_json(()),
        resolved_url=clean_url(record.resolved_url),
        chunk_count=0,
        corpus_file=None,
        recorded_utc=recorded_utc,
    )
    return values


def provenance_entry(row: dict[str, object]) -> ProvenanceSourceEntry:
    fields = {name: row[name] for name in ProvenanceSourceEntry.model_fields if name in row}
    fields["authors"] = parse_text_tuple(row["authors"])
    return ProvenanceSourceEntry.model_validate(fields)


def ledger_row(row: dict[str, object]) -> ChunkLedgerRow:
    fields = {name: row[name] for name in ChunkLedgerRow.model_fields}
    fields["heading_path"] = parse_text_tuple(row["heading_path"])
    fields["canonical_id"] = CanonicalSourceId(str(row["canonical_id"]))
    return ChunkLedgerRow.model_validate(fields)
