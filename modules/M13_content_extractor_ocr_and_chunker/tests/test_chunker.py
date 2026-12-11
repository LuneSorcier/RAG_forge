from m02_runtime.contracts import CanonicalSourceId
from m13_content_extractor.chunker import chunk_sections
from m13_content_extractor.markdown_sections import (
    DocumentSection,
    PageSpan,
    parse_markdown_sections,
)


def _char_tokens(text: str) -> int:
    return max(1, len(text))


def test_chunks_never_cross_headings() -> None:
    md = "# Chapter One\n\nAlpha paragraph.\n\n## Section Two\n\nBeta paragraph."
    sections = parse_markdown_sections(md)
    chunks = chunk_sections(
        CanonicalSourceId("url:1"),
        sections,
        _char_tokens,
        max_chunk_tokens=100,
        chunk_overlap_tokens=10,
    )
    assert len(chunks) == 2
    assert chunks[0].heading_path == ("Chapter One",)
    assert chunks[1].heading_path == ("Chapter One", "Section Two")


def test_unspaced_japanese_splits_at_sentence_ends() -> None:
    sentence = "検索技術は重要です。"
    text = sentence * 12
    sections = parse_markdown_sections(text)
    chunks = chunk_sections(
        CanonicalSourceId("url:ja"),
        sections,
        _char_tokens,
        max_chunk_tokens=45,
        chunk_overlap_tokens=10,
    )
    assert len(chunks) >= 3
    for chunk in chunks:
        assert chunk.token_count <= 45
        assert chunk.markdown_text.endswith("。")


def test_page_spans_preserved_across_chunks() -> None:
    section = DocumentSection(
        heading_path=("Intro",),
        spans=(
            PageSpan(page_number=1, text="First page paragraph."),
            PageSpan(page_number=2, text="Second page paragraph."),
        ),
    )
    chunks = chunk_sections(
        CanonicalSourceId("url:pdf"),
        (section,),
        _char_tokens,
        max_chunk_tokens=100,
        chunk_overlap_tokens=0,
    )
    assert len(chunks) == 1
    assert chunks[0].page_start == 1
    assert chunks[0].page_end == 2


def test_paragraph_overlap_and_multilingual_sentence_marks() -> None:
    para = (
        'Alpha "first"? Bravo! Charlie. '
        "Delta। Echo॥ Foxtrot؟ Golf\u06d4 Hotel። "
        "India。 Juliet\uff01 Kilo\uff1f"
    )
    sections = parse_markdown_sections(para)
    chunks = chunk_sections(
        CanonicalSourceId("url:multi"),
        sections,
        _char_tokens,
        max_chunk_tokens=40,
        chunk_overlap_tokens=16,
    )
    assert len(chunks) >= 3
    assert all(ch.token_count <= 40 for ch in chunks)
    assert any(
        ch.markdown_text.startswith("Charlie.") or "Delta।" in ch.markdown_text for ch in chunks[1:]
    )
    assert any(
        chunks[i].markdown_text.split()[-1] in chunks[i + 1].markdown_text
        for i in range(len(chunks) - 1)
    )


def test_single_char_fallback_without_punctuation() -> None:
    text = "あ" * 120
    sections = parse_markdown_sections(text)
    chunks = chunk_sections(
        CanonicalSourceId("url:chars"),
        sections,
        _char_tokens,
        max_chunk_tokens=50,
        chunk_overlap_tokens=10,
    )
    assert len(chunks) >= 3
    assert all(ch.token_count <= 50 for ch in chunks)
