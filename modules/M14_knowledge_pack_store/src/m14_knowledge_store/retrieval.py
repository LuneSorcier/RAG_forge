import sqlite3
import unicodedata
from dataclasses import dataclass

import sqlite_vec

from m02_runtime.contracts import CanonicalSourceId
from m04_embeddings.contracts import EmbeddingEngine
from m14_knowledge_store.contracts import HybridSearchHit, RetrievalSettings
from m14_knowledge_store.records import parse_text_tuple
from m14_knowledge_store.schema import chunk_rows_by_id
from m14_knowledge_store.search_text import is_token_character, keyword_match_expression

SNIPPET_LENGTH: int = 240
SNIPPET_LEAD: int = 60
MAX_COSINE_DISTANCE: float = 2.0


@dataclass(frozen=True)
class FusedCandidate:
    rowid: int
    score: float
    keyword_rank: int | None
    semantic_rank: int | None


def keyword_candidates(connection: sqlite3.Connection, query_text: str, limit: int) -> list[int]:
    expression = keyword_match_expression(query_text)
    if expression is None:
        return []
    rows = connection.execute(
        "SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? "
        "ORDER BY bm25(chunks_fts), rowid LIMIT ?",
        (expression, limit),
    )
    return [int(row[0]) for row in rows]


def semantic_candidates(
    connection: sqlite3.Connection, engine: EmbeddingEngine, query_text: str, limit: int
) -> list[int]:
    if not query_text.strip():
        return []
    vector = engine.embed([query_text], "query").vectors[0]
    if not any(vector):
        return []
    rows = connection.execute(
        "SELECT rowid, distance FROM chunk_vectors WHERE embedding MATCH ? AND k = ? "
        "ORDER BY distance",
        (sqlite_vec.serialize_float32(list(vector)), limit),
    ).fetchall()
    ordered = sorted(
        (MAX_COSINE_DISTANCE if distance is None else float(distance), int(rowid))
        for rowid, distance in rows
    )
    return [rowid for _, rowid in ordered]


def fuse_rankings(keyword: list[int], semantic: list[int], rrf_k: int) -> list[FusedCandidate]:
    keyword_rank = {rowid: rank for rank, rowid in enumerate(keyword, start=1)}
    semantic_rank = {rowid: rank for rank, rowid in enumerate(semantic, start=1)}
    fused: list[FusedCandidate] = []
    for rowid in dict.fromkeys([*keyword, *semantic]):
        ranks = [rank for rank in (keyword_rank.get(rowid), semantic_rank.get(rowid)) if rank]
        fused.append(
            FusedCandidate(
                rowid=rowid,
                score=sum(1.0 / (rrf_k + rank) for rank in ranks),
                keyword_rank=keyword_rank.get(rowid),
                semantic_rank=semantic_rank.get(rowid),
            )
        )
    fused.sort(
        key=lambda item: (
            -item.score,
            item.keyword_rank or len(keyword) + 1,
            item.semantic_rank or len(semantic) + 1,
            item.rowid,
        )
    )
    return fused


def _snippet_words(query_text: str) -> list[str]:
    words = (unicodedata.normalize("NFKC", part).lower() for part in query_text.split())
    return [word for word in words if any(is_token_character(char) for char in word)]


def make_snippet(text: str, query_text: str) -> str:
    lowered = text.lower()
    positions = [lowered.find(word) for word in _snippet_words(query_text)]
    found = [position for position in positions if position >= 0]
    start = max(0, min(found) - SNIPPET_LEAD) if found else 0
    snippet = " ".join(text[start : start + SNIPPET_LENGTH].split())
    return snippet if start == 0 else f"…{snippet}"


def build_hits(
    connection: sqlite3.Connection,
    fused: list[FusedCandidate],
    titles: dict[str, str],
    query_text: str,
) -> tuple[HybridSearchHit, ...]:
    rows = chunk_rows_by_id(connection, [item.rowid for item in fused])
    hits: list[HybridSearchHit] = []
    for item in fused:
        row = rows.get(item.rowid)
        if row is None:
            continue
        canonical_id = str(row["canonical_id"])
        page_start = row["page_start"]
        hits.append(
            HybridSearchHit(
                chunk_id=str(row["chunk_id"]),
                canonical_id=CanonicalSourceId(canonical_id),
                source_title=titles.get(canonical_id, canonical_id),
                heading_path=parse_text_tuple(row["heading_path"]),
                page_start=page_start if isinstance(page_start, int) else None,
                score=item.score,
                keyword_rank=item.keyword_rank,
                semantic_rank=item.semantic_rank,
                snippet=make_snippet(str(row["text"]), query_text),
            )
        )
    return tuple(hits)


def effective_top_k(requested: int | None, settings: RetrievalSettings) -> int:
    wanted = settings.default_top_k if requested is None else requested
    return max(1, min(wanted, settings.max_top_k))
