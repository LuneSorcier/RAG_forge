import zipfile
from pathlib import Path

from m13_content_extractor.epub_extract import extract_epub
from m13_content_extractor.format_detect import detect_format_and_precheck
from m13_content_extractor.html_extract import (
    collect_linked_documents,
    extract_web_html,
    html_to_markdown_fallback,
)


def test_html_saved_as_pdf_rejected(tmp_path: Path) -> None:
    bad_pdf = tmp_path / "login.pdf"
    bad_pdf.write_text("<!doctype html><html><body>Sign in</body></html>", encoding="utf-8")
    probe = detect_format_and_precheck(bad_pdf, "application/pdf")
    assert probe.rejection_code == "REJECTED_HTML_ERROR_PAGE"


def test_web_html_removes_noise_and_collects_links() -> None:
    html = (
        "<html><body><nav>Menu</nav><main><h1>Title</h1><p>Main article body.</p>"
        '<a href="/files/a.pdf">A</a><a href="https://ex.org/b.pdf">B</a>'
        '<a href="/files/a.pdf">Dup</a><a href="ftp://ex.org/c.pdf">FTP</a>'
        "</main><script>alert(1)</script></body></html>"
    )
    links = collect_linked_documents(html, "https://example.org/post", 20)
    assert links == ("https://example.org/files/a.pdf", "https://ex.org/b.pdf")
    md, _ = extract_web_html(html, "https://example.org/post", 20)
    assert "Main article body." in md
    assert "alert(1)" not in md


def test_epub_spine_order_and_size_limit(tmp_path: Path) -> None:
    epub_path = tmp_path / "book.epub"
    with zipfile.ZipFile(epub_path, "w") as zf:
        zf.writestr(
            "META-INF/container.xml",
            "<container><rootfiles>"
            '<rootfile full-path="OEBPS/content.opf"/>'
            "</rootfiles></container>",
        )
        zf.writestr(
            "OEBPS/content.opf",
            "<package><manifest>"
            '<item id="c2" href="z_first.xhtml"/>'
            '<item id="c1" href="a_second.xhtml"/>'
            '</manifest><spine><itemref idref="c2"/><itemref idref="c1"/></spine></package>',
        )
        zf.writestr("OEBPS/z_first.xhtml", "<html><body><h1>First</h1><p>One.</p></body></html>")
        zf.writestr("OEBPS/a_second.xhtml", "<html><body><h1>Second</h1><p>Two.</p></body></html>")
    res = extract_epub(epub_path, 1_000_000)
    assert res.rejection_code is None
    assert res.markdown_text.index("First") < res.markdown_text.index("Second")
    too_big = extract_epub(epub_path, 100)
    assert too_big.rejection_code == "REJECTED_TOO_LARGE"


def test_linked_docs_cap_and_fallback_markdown() -> None:
    html = (
        "<html><body><header>Top</header><article><h2>Sub</h2><p>Body</p>"
        '<a href="/rel.pdf">R</a><a href="https://ex.org/1.epub">E</a>'
        '<a href="https://ex.org/2.txt">T</a></article><footer>End</footer></body></html>'
    )
    assert collect_linked_documents(html, None, 20) == (
        "https://ex.org/1.epub",
        "https://ex.org/2.txt",
    )
    assert collect_linked_documents(html, "https://ex.org/", 2) == (
        "https://ex.org/rel.pdf",
        "https://ex.org/1.epub",
    )
    md = html_to_markdown_fallback(html)
    assert "## Sub" in md
    assert "Top" not in md
    assert "End" not in md
