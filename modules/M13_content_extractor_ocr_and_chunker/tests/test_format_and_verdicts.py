import zipfile
from pathlib import Path

import pytest

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import Cancelled, CanonicalSourceId, RuntimeOpenRequest
from m13_content_extractor.api import extract
from m13_content_extractor.contracts import ExtractionRequest, ExtractionSettings


def _tok(text: str) -> int:
    return max(1, len(text))


def test_html_error_page_saved_as_pdf_and_epub(tmp_path: Path) -> None:
    html_body = "<!doctype html><html><body><p>Login required</p></body></html>"
    pdf_file = tmp_path / "err.pdf"
    epub_file = tmp_path / "err.epub"
    pdf_file.write_text(html_body, encoding="utf-8")
    epub_file.write_text(html_body, encoding="utf-8")
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        res_pdf = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("t:1"),
                file_path=pdf_file,
                source_title="Err PDF",
                source_kind="academic_paper",
            ),
            _tok,
        )
        res_epub = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("t:2"),
                file_path=epub_file,
                source_title="Err EPUB",
                source_kind="book",
            ),
            _tok,
        )
    assert res_pdf.verdict.verdict_code == "REJECTED_HTML_ERROR_PAGE"
    assert res_epub.verdict.verdict_code == "REJECTED_HTML_ERROR_PAGE"


def test_corrupt_binary_and_js_empty_html(tmp_path: Path) -> None:
    bad_bin = tmp_path / "bad.bin"
    bad_bin.write_bytes(b"\x00\xff\xfe\xfd")
    js_html = tmp_path / "app.html"
    js_html.write_text(
        "<!doctype html><html><body><div id='root'></div><script>init();</script></body></html>",
        encoding="utf-8",
    )
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        res_bin = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("t:3"),
                file_path=bad_bin,
                source_title="Bad",
                source_kind="web_page",
            ),
            _tok,
        )
        res_html = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("t:4"),
                file_path=js_html,
                source_title="JS App",
                source_kind="web_page",
            ),
            _tok,
        )
    assert res_bin.verdict.verdict_code == "REJECTED_CORRUPT_FILE"
    assert res_html.verdict.verdict_code == "REJECTED_EMPTY_OR_STUB"
    assert res_html.verdict.detail == "no readable text (the page may need JavaScript)"


def test_too_large_and_cancelled(tmp_path: Path) -> None:
    epub_file = tmp_path / "big.epub"
    with zipfile.ZipFile(epub_file, "w") as zf:
        zf.writestr(
            "META-INF/container.xml",
            "<container><rootfiles>"
            '<rootfile full-path="OEBPS/content.opf"/>'
            "</rootfiles></container>",
        )
        zf.writestr(
            "OEBPS/content.opf",
            "<package><manifest><item id='c1' href='a.xhtml'/></manifest>"
            "<spine><itemref idref='c1'/></spine></package>",
        )
        zf.writestr("OEBPS/a.xhtml", "<html><body><p>" + ("Word " * 200) + "</p></body></html>")
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        write_section(ctx, "extraction", ExtractionSettings(max_unpacked_bytes=50))
        res_big = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("t:5"),
                file_path=epub_file,
                source_title="Big EPUB",
                source_kind="book",
            ),
            _tok,
        )
        assert res_big.verdict.verdict_code == "REJECTED_TOO_LARGE"
        ctx.cancel.cancel()
        with pytest.raises(Cancelled):
            extract(
                ctx,
                ExtractionRequest(
                    canonical_id=CanonicalSourceId("t:6"),
                    file_path=epub_file,
                    source_title="Cancelled",
                    source_kind="book",
                ),
                _tok,
            )


def test_pdf_corrupt_stream_and_stub_text(tmp_path: Path) -> None:
    corrupt_pdf = tmp_path / "corrupt_body.pdf"
    corrupt_pdf.write_bytes(b"%PDF-1.4\nnot-valid-objects\nstartxref\n0\n%%EOF\n")
    stub_txt = tmp_path / "stub.txt"
    stub_txt.write_text("Too short.", encoding="utf-8")
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        res_corrupt = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("t:7"),
                file_path=corrupt_pdf,
                source_title="Corrupt Body PDF",
                source_kind="academic_paper",
            ),
            _tok,
        )
        res_stub = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("t:8"),
                file_path=stub_txt,
                source_title="Stub Text",
                source_kind="web_page",
            ),
            _tok,
        )
    assert (res_corrupt.verdict.verdict_code, res_corrupt.verdict.detected_format) == (
        "REJECTED_CORRUPT_FILE",
        "pdf",
    )
    assert res_stub.verdict.verdict_code == "REJECTED_EMPTY_OR_STUB"


def test_pdf_max_pages(tmp_path: Path) -> None:
    fixtures = Path(__file__).resolve().parent / "fixtures"
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        write_section(ctx, "extraction", ExtractionSettings(max_pages=2))
        res_pages = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("t:9"),
                file_path=fixtures / "01_clean_3page.pdf",
                source_title="Three Page PDF",
                source_kind="academic_paper",
            ),
            _tok,
        )
    assert res_pages.verdict.verdict_code == "REJECTED_TOO_LARGE"
