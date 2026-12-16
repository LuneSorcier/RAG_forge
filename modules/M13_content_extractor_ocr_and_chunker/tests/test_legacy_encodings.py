from pathlib import Path

from m02_runtime.api import open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m13_content_extractor.api import extract
from m13_content_extractor.contracts import ExtractionRequest
from m13_content_extractor.format_detect import detect_format_and_precheck


def _token_count(text: str) -> int:
    return max(1, len(text))


def _korean_article_html(head_tag: str) -> str:
    paragraph = (
        "멍게 양식 산업은 한국 연안의 수온 변화와 염분 관리가 매우 중요합니다. "
        "똠방각하 시절부터 내려온 전통 어업과 현대 양식 기술의 결합은 생산량을 높입니다. "
    ) * 6
    return (
        f"<!doctype html><html lang='ko'><head>{head_tag}<title>멍게 양식 연구</title></head>"
        f"<body><article><h1>멍게 양식 기술</h1><p>{paragraph}</p></article></body></html>"
    )


def _japanese_article_html(head_tag: str) -> str:
    paragraph = (
        "マボヤの養殖は三陸沿岸で広く行われており、水温管理と種苗生産が不可欠です。"
        "漁業協同組合では水質検査と付着生物の除去を継続的に実施しています。"
    ) * 6
    return (
        f"<!doctype html><html lang='ja'><head>{head_tag}<title>マボヤ養殖</title></head>"
        f"<body><article><h1>マボヤ養殖技術</h1><p>{paragraph}</p></article></body></html>"
    )


def test_euc_kr_cp949_html_extracts_as_valid_embedded_text(tmp_path: Path) -> None:
    html_file = tmp_path / "korean_news.html"
    raw_bytes = _korean_article_html("<meta charset='euc-kr'>").encode("cp949")
    assert b"\x00" not in raw_bytes
    html_file.write_bytes(raw_bytes)
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        outcome = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("url:ko-news-1"),
                file_path=html_file,
                declared_content_type="text/html",
                source_title="Korean News",
                source_kind="web_page",
                language_hint="ko",
            ),
            _token_count,
        )
    assert outcome.verdict.passed is True
    assert outcome.verdict.verdict_code == "VALID_EMBEDDED_TEXT"
    assert outcome.verdict.detected_format == "html"
    assert outcome.full_markdown is not None
    assert "멍게" in outcome.full_markdown
    assert "똠방각하" in outcome.full_markdown


def test_declared_header_and_language_hint_fallback_korean_html(tmp_path: Path) -> None:
    no_meta = tmp_path / "korean_no_meta.html"
    no_meta.write_bytes(_korean_article_html("").encode("cp949"))
    header_probe = detect_format_and_precheck(no_meta, "text/html; charset=euc-kr")
    assert header_probe.rejection_code is None
    assert header_probe.detected_format == "html"
    assert header_probe.detected_encoding == "cp949"

    hint_probe = detect_format_and_precheck(no_meta, "text/html", language_hint="ko")
    assert hint_probe.rejection_code is None
    assert hint_probe.detected_encoding == "cp949"

    lying = tmp_path / "korean_lying_header.html"
    lying.write_bytes(_korean_article_html("<meta charset='euc-kr'>").encode("cp949"))
    lying_probe = detect_format_and_precheck(lying, "text/html; charset=utf-8")
    assert lying_probe.rejection_code is None
    assert lying_probe.detected_encoding == "cp949"

    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        outcome = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("url:ko-news-2"),
                file_path=no_meta,
                declared_content_type="text/html",
                source_title="Korean No Meta",
                source_kind="web_page",
                language_hint="ko",
            ),
            _token_count,
        )
    assert outcome.verdict.passed is True
    assert outcome.verdict.verdict_code == "VALID_EMBEDDED_TEXT"
    assert outcome.full_markdown is not None
    assert "멍게" in outcome.full_markdown


def test_shift_jis_japanese_html_extracts_as_valid(tmp_path: Path) -> None:
    meta = '<meta http-equiv="Content-Type" content="text/html; charset=Shift_JIS">'
    ja_file = tmp_path / "japan_news.html"
    ja_bytes = _japanese_article_html(meta).encode("cp932")
    assert b"\x00" not in ja_bytes
    ja_file.write_bytes(ja_bytes)

    ja_no_meta = tmp_path / "japan_no_meta.html"
    ja_no_meta.write_bytes(_japanese_article_html("").encode("cp932"))
    ja_probe = detect_format_and_precheck(ja_no_meta, "text/html", language_hint="ja")
    assert ja_probe.detected_encoding == "cp932"

    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        ja_out = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("url:ja-news-1"),
                file_path=ja_file,
                declared_content_type="text/html",
                source_title="Japanese News",
                source_kind="web_page",
                language_hint="ja",
            ),
            _token_count,
        )
    assert ja_out.verdict.passed is True
    assert ja_out.verdict.verdict_code == "VALID_EMBEDDED_TEXT"
    assert ja_out.full_markdown is not None
    assert "マボヤ" in ja_out.full_markdown


def test_gb_chinese_and_utf8_bom_html_extract_cleanly(tmp_path: Path) -> None:
    zh_file = tmp_path / "zh_gb.html"
    zh_html = (
        "<!doctype html><html><head><meta charset='gb2312'></head>"
        "<body><p>海鞘养殖技术研究报告</p></body></html>"
    )
    zh_file.write_bytes(zh_html.encode("gb18030"))
    assert detect_format_and_precheck(zh_file, "text/html").detected_encoding == "gb18030"

    bom_file = tmp_path / "utf8_bom.html"
    bom_body = "Marine biology research note. " * 15
    bom_html = f"<!doctype html><html><body><p>{bom_body}</p></body></html>"
    bom_file.write_bytes(b"\xef\xbb\xbf" + bom_html.encode("utf-8"))
    assert detect_format_and_precheck(bom_file, "text/html").detected_encoding == "utf-8-sig"

    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        bom_out = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("url:bom-1"),
                file_path=bom_file,
                declared_content_type="text/html",
                source_title="BOM HTML",
                source_kind="web_page",
            ),
            _token_count,
        )
    assert bom_out.verdict.passed is True
    assert bom_out.full_markdown is not None
    assert not bom_out.full_markdown.startswith("\ufeff")


def test_random_binary_and_nul_bytes_rejected_as_corrupt(tmp_path: Path) -> None:
    fixtures = Path(__file__).resolve().parent / "fixtures"
    non_nul_bin = tmp_path / "random_non_nul.bin"
    non_nul_bin.write_bytes(bytes(range(128, 255)) * 4)
    assert detect_format_and_precheck(non_nul_bin, None).rejection_code == "REJECTED_CORRUPT_FILE"
    assert (
        detect_format_and_precheck(non_nul_bin, "text/html", language_hint="ko").rejection_code
        == "REJECTED_CORRUPT_FILE"
    )

    nul_html = tmp_path / "nul_euc_kr.html"
    nul_html.write_bytes(_korean_article_html("<meta charset='euc-kr'>").encode("cp949") + b"\x00")
    nul_probe = detect_format_and_precheck(
        nul_html, "text/html; charset=euc-kr", language_hint="ko"
    )
    assert nul_probe.rejection_code == "REJECTED_CORRUPT_FILE"

    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        rand_out = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("url:rand-1"),
                file_path=fixtures / "12_random_bytes.bin",
                source_title="Random Fixture",
                source_kind="web_page",
            ),
            _token_count,
        )
    assert rand_out.verdict.verdict_code == "REJECTED_CORRUPT_FILE"


def test_bad_pdf_signature_and_legacy_html_as_pdf_rejected(tmp_path: Path) -> None:
    bad_pdf = tmp_path / "korean_non_html.pdf"
    bad_pdf.write_bytes("멍게 양식 연구 보고서".encode("cp949"))
    assert (
        detect_format_and_precheck(bad_pdf, "application/pdf").rejection_code
        == "REJECTED_CORRUPT_FILE"
    )

    html_pdf = tmp_path / "korean_html_as.pdf"
    html_pdf.write_bytes(_korean_article_html("<meta charset='euc-kr'>").encode("cp949"))
    assert (
        detect_format_and_precheck(html_pdf, "application/pdf").rejection_code
        == "REJECTED_HTML_ERROR_PAGE"
    )
