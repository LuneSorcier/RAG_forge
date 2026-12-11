from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import CanonicalSourceId, SourceKind
from m04_embeddings.api import FakeEmbeddingEngine
from m14_knowledge_store.contracts import (
    ChunkInput,
    PackOpenRequest,
    PackSummary,
    SourceCommitRecord,
    SourceOutcomeRecord,
)
from m14_knowledge_store.packs import pack_dir_for
from m14_knowledge_store.reader import read_session, summary_from
from m14_knowledge_store.writer import DATABASE_FILE, writer_session

SAMPLE_TITLE: str = "Sample Knowledge Pack"
SAMPLE_PLAN_TEXT: str = '{"topic": "Sample Knowledge Pack", "items": []}\n'
PIECES_PER_SOURCE: int = 9
PORTUGUESE_PIECE: str = "A busca híbrida combina palavras-chave e vetores numa só lista."


def source_a_texts() -> tuple[str, ...]:
    return tuple(
        f"Garden note {number}: tomatoes need sunlight, compost and steady watering in summer."
        for number in range(1, PIECES_PER_SOURCE + 1)
    )


def source_b_texts() -> tuple[str, ...]:
    return tuple(
        f"Hybrid search part {number}: hybrid search fuses keyword ranking with vector ranking."
        for number in range(1, PIECES_PER_SOURCE + 1)
    )


def source_c_texts() -> tuple[str, ...]:
    bread = (
        f"Bread recipe step {number}: knead the dough, let it rest and bake it slowly."
        for number in range(2, PIECES_PER_SOURCE + 1)
    )
    return (PORTUGUESE_PIECE, *bread)


def _chunks(texts: tuple[str, ...], *, with_pages: bool) -> tuple[ChunkInput, ...]:
    return tuple(
        ChunkInput(
            chunk_index=index,
            heading_path=("Part", f"Section {index + 1}"),
            page_start=index + 1 if with_pages else None,
            page_end=index + 1 if with_pages else None,
            text=text,
        )
        for index, text in enumerate(texts)
    )


def sample_commit(
    letter: str, texts: tuple[str, ...], kind: SourceKind, *, with_pages: bool
) -> SourceCommitRecord:
    title = f"Sample Source {letter}"
    return SourceCommitRecord(
        canonical_id=CanonicalSourceId(f"url:sample{letter.lower()}000000000"),
        title=title,
        authors=(f"Author {letter}",),
        publication_year=2024,
        doi=None,
        isbn=None,
        arxiv_id=None,
        license_label="CC-BY-4.0",
        source_kind=kind,
        acquisition_channel="open_link",
        resolved_url=f"https://example.org/sample-{letter.lower()}.pdf",
        sha256_hex=f"{ord(letter):064x}",
        byte_size=1024,
        verdict_code="VALID_EMBEDDED_TEXT",
        language="en",
        linked_documents=(),
        full_markdown=f"# {title}\n\n" + "\n\n".join(texts) + "\n",
        chunks=_chunks(texts, with_pages=with_pages),
    )


def sample_rejection() -> SourceOutcomeRecord:
    return SourceOutcomeRecord(
        canonical_id=CanonicalSourceId("url:sampled000000000"),
        title="Sample Source D",
        authors=("Author D",),
        source_kind="web_page",
        outcome="rejected",
        reason_code="REJECTED_OFF_TOPIC",
        detail="the page was about a different topic",
        resolved_url="https://example.org/sample-d.html",
    )


def build_sample_pack(context: RuntimeContext, topic_slug: str) -> PackSummary:
    request = PackOpenRequest(
        topic_slug=topic_slug, canonical_title=SAMPLE_TITLE, brief_hash="sample-brief"
    )
    with writer_session(context, request, FakeEmbeddingEngine()) as writer:
        writer.save_plan_text(SAMPLE_PLAN_TEXT)
        writer.commit_source(sample_commit("A", source_a_texts(), "book", with_pages=False))
        writer.commit_source(
            sample_commit("B", source_b_texts(), "academic_paper", with_pages=True)
        )
        writer.commit_source(sample_commit("C", source_c_texts(), "web_page", with_pages=False))
        writer.record_outcome(sample_rejection())
        writer.seal()
    with read_session(pack_dir_for(context, topic_slug) / DATABASE_FILE) as (connection, _):
        return summary_from(connection)
