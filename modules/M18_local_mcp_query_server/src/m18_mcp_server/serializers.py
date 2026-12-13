from m02_runtime.contracts import CanonicalSourceId, JsonValue
from m14_knowledge_store.contracts import (
    HybridQueryResponse,
    HybridSearchHit,
    PackSummary,
    ProvenanceManifest,
    ProvenanceSourceEntry,
)
from m18_mcp_server.contracts import UNTRUSTED_CONTENT_NOTICE, McpKnowledgePackEntry


def pack_entry_from_summary(summary: PackSummary) -> McpKnowledgePackEntry:
    return McpKnowledgePackEntry(
        topic_slug=summary.topic_slug,
        source_count=summary.source_count,
        chunk_count=summary.chunk_count,
        embedding_model=summary.embedding_model,
    )


def pack_entries_to_json(entries: tuple[McpKnowledgePackEntry, ...]) -> list[JsonValue]:
    return [
        {
            "topic_slug": entry.topic_slug,
            "source_count": entry.source_count,
            "chunk_count": entry.chunk_count,
            "embedding_model": entry.embedding_model,
        }
        for entry in entries
    ]


def hit_to_json(hit: HybridSearchHit) -> dict[str, JsonValue]:
    heading_items: list[JsonValue] = list(hit.heading_path)
    return {
        "chunk_id": hit.chunk_id,
        "canonical_id": str(hit.canonical_id),
        "source_title": hit.source_title,
        "heading_path": heading_items,
        "page_start": hit.page_start,
        "score": hit.score,
        "keyword_rank": hit.keyword_rank,
        "semantic_rank": hit.semantic_rank,
        "snippet": hit.snippet,
    }


def search_response_to_json(response: HybridQueryResponse) -> dict[str, JsonValue]:
    hits_list: list[JsonValue] = [hit_to_json(hit) for hit in response.hits]
    return {
        "topic_slug": response.topic_slug,
        "embedding_model": response.embedding_model,
        "retrieval_mode": response.retrieval_mode,
        "untrusted_content_notice": UNTRUSTED_CONTENT_NOTICE,
        "hits": hits_list,
    }


def source_document_to_json(
    topic_slug: str,
    canonical_id: CanonicalSourceId,
    markdown: str,
) -> dict[str, JsonValue]:
    return {
        "topic_slug": topic_slug,
        "canonical_id": str(canonical_id),
        "untrusted_content_notice": UNTRUSTED_CONTENT_NOTICE,
        "markdown": markdown,
    }


def manifest_source_to_json(entry: ProvenanceSourceEntry) -> dict[str, JsonValue]:
    authors_list: list[JsonValue] = list(entry.authors)
    return {
        "canonical_id": str(entry.canonical_id),
        "title": entry.title,
        "authors": authors_list,
        "publication_year": entry.publication_year,
        "doi": entry.doi,
        "isbn": entry.isbn,
        "arxiv_id": entry.arxiv_id,
        "license_label": entry.license_label,
        "source_kind": entry.source_kind,
        "language": entry.language,
        "outcome": entry.outcome,
        "reason_code": entry.reason_code,
        "acquisition_channel": entry.acquisition_channel,
        "resolved_url": entry.resolved_url,
        "sha256_hex": entry.sha256_hex,
        "byte_size": entry.byte_size,
        "verdict_code": entry.verdict_code,
        "chunk_count": entry.chunk_count,
        "corpus_file": entry.corpus_file,
        "recorded_utc": entry.recorded_utc,
    }


def manifest_to_json(manifest: ProvenanceManifest) -> dict[str, JsonValue]:
    counts: dict[str, JsonValue] = {
        "committed": manifest.counts.committed,
        "rejected": manifest.counts.rejected,
        "skipped_unavailable": manifest.counts.skipped_unavailable,
        "deferred_human": manifest.counts.deferred_human,
        "failed": manifest.counts.failed,
    }
    sources: list[JsonValue] = [manifest_source_to_json(item) for item in manifest.sources]
    return {
        "pack_format_version": manifest.pack_format_version,
        "topic_slug": manifest.topic_slug,
        "canonical_title": manifest.canonical_title,
        "brief_hash": manifest.brief_hash,
        "embedding_model": manifest.embedding_model,
        "embedding_dimensions": manifest.embedding_dimensions,
        "created_utc": manifest.created_utc,
        "sealed_utc": manifest.sealed_utc,
        "counts": counts,
        "sources": sources,
    }
