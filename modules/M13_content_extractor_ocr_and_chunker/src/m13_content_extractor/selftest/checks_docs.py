from m02_runtime.contracts import CanonicalSourceId
from m13_content_extractor.contracts import (
    DEFAULT_MAX_CHUNK_TOKENS,
    ExtractionOutcome,
    ExtractionRequest,
)
from m13_content_extractor.process_runner import extract_in_child_process as extract
from m13_content_extractor.selftest.checks_pdf import (
    SelfTestCheck,
    SelfTestLab,
    approx_token_counter,
)

S_EPUB: str = "EPUB book: accepted, chapters in reading order, headings kept"
S_WEB: str = (
    "Web page: accepted, main text kept, menus, cookie banner and scripts removed, "
    "its 2 linked PDF files listed"
)
S_JA_TEXT: str = "Japanese text without spaces: accepted and cut at sentence ends"
S_MARKDOWN: str = "Markdown file: accepted, headings kept"
S_PLAIN_TEXT: str = "Plain text file: accepted"
S_ALL_CHUNKS: str = (
    "Every text piece is at most 480 tokens and records its page numbers and section headings"
)


def check_epub(
    lab: SelfTestLab,
    outcomes: list[tuple[str, ExtractionOutcome]],
) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:06"),
            file_path=lab.fixtures_dir / "06_sample_book.epub",
            source_title="Sample Book",
            source_kind="book",
        ),
        approx_token_counter,
    )
    outcomes.append(("structured", out))
    md = out.full_markdown or ""
    in_order = (
        "Chapter One" in md
        and "Chapter Two" in md
        and "Chapter Three" in md
        and md.index("Chapter One") < md.index("Chapter Two") < md.index("Chapter Three")
    )
    passed = out.verdict.passed and in_order and any(ch.heading_path for ch in out.chunks)
    return SelfTestCheck(
        sentence=S_EPUB,
        passed=passed,
        expected="Chapters 1->2->3 in order with headings",
        actual=f"{out.verdict.verdict_code}, in_order={in_order}",
    )


def check_web_page(
    lab: SelfTestLab,
    outcomes: list[tuple[str, ExtractionOutcome]],
) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:07"),
            file_path=lab.fixtures_dir / "07_web_article.html",
            source_title="Web Article",
            source_kind="web_page",
            source_url="https://example.org/guides/rag",
        ),
        approx_token_counter,
    )
    outcomes.append(("structured", out))
    md = out.full_markdown or ""
    clean = (
        "Offline Hybrid Retrieval" in md
        and "Home" not in md
        and "Accept all cookies" not in md
        and "trackVisitor" not in md
    )
    expected_links = (
        "https://example.org/papers/rag-survey.pdf",
        "https://example.org/docs/hybrid-index.pdf",
    )
    passed = out.verdict.passed and clean and out.linked_documents == expected_links
    return SelfTestCheck(
        sentence=S_WEB,
        passed=passed,
        expected="Main text kept, noise removed, 2 linked PDFs",
        actual=f"{out.verdict.verdict_code}, clean={clean}, links={len(out.linked_documents)}",
    )


def check_japanese_text(
    lab: SelfTestLab,
    outcomes: list[tuple[str, ExtractionOutcome]],
) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:08"),
            file_path=lab.fixtures_dir / "08_japanese_unspaced.txt",
            source_title="Japanese Text",
            source_kind="web_page",
        ),
        approx_token_counter,
    )
    outcomes.append(("plain", out))
    passed = (
        out.verdict.passed
        and len(out.chunks) >= 2
        and all(ch.markdown_text.endswith("\u3002") for ch in out.chunks[:-1])
    )
    return SelfTestCheck(
        sentence=S_JA_TEXT,
        passed=passed,
        expected="Accepted and split at \u3002",
        actual=f"{out.verdict.verdict_code}, chunks={len(out.chunks)}",
    )


def check_markdown_file(
    lab: SelfTestLab,
    outcomes: list[tuple[str, ExtractionOutcome]],
) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:09"),
            file_path=lab.fixtures_dir / "09_sample_notes.md",
            source_title="Sample Notes",
            source_kind="web_page",
        ),
        approx_token_counter,
    )
    outcomes.append(("structured", out))
    passed = out.verdict.passed and any(ch.heading_path for ch in out.chunks)
    return SelfTestCheck(
        sentence=S_MARKDOWN,
        passed=passed,
        expected="Accepted with headings",
        actual=f"{out.verdict.verdict_code}, chunks={len(out.chunks)}",
    )


def check_plain_text(
    lab: SelfTestLab,
    outcomes: list[tuple[str, ExtractionOutcome]],
) -> SelfTestCheck:
    out = extract(
        lab.context,
        ExtractionRequest(
            canonical_id=CanonicalSourceId("selftest:10"),
            file_path=lab.fixtures_dir / "10_plain_text.txt",
            source_title="Plain Text",
            source_kind="web_page",
        ),
        approx_token_counter,
    )
    outcomes.append(("plain", out))
    return SelfTestCheck(
        sentence=S_PLAIN_TEXT,
        passed=out.verdict.passed and len(out.chunks) >= 1,
        expected="VALID_EMBEDDED_TEXT",
        actual=out.verdict.verdict_code,
    )


def check_all_chunks(outcomes: list[tuple[str, ExtractionOutcome]]) -> SelfTestCheck:
    total = 0
    bad_tokens = 0
    bad_pages = 0
    missing_headings = 0
    for kind, out in outcomes:
        if kind in {"clean_pdf", "structured"} and not any(ch.heading_path for ch in out.chunks):
            missing_headings += 1
        for ch in out.chunks:
            total += 1
            if ch.token_count <= 0 or ch.token_count > DEFAULT_MAX_CHUNK_TOKENS:
                bad_tokens += 1
            if kind in {"clean_pdf", "scanned_pdf"} and (
                ch.page_start is None or ch.page_end is None or ch.page_start > ch.page_end
            ):
                bad_pages += 1
    passed = total > 0 and bad_tokens == 0 and bad_pages == 0 and missing_headings == 0
    return SelfTestCheck(
        sentence=S_ALL_CHUNKS,
        passed=passed,
        expected="total>0, bad_tokens=0, bad_pages=0, missing_headings=0",
        actual=(
            f"total={total}, bad_tokens={bad_tokens}, "
            f"bad_pages={bad_pages}, missing_headings={missing_headings}"
        ),
    )
