import json
from pathlib import Path

import pytest

from m02_runtime.api import open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m13_content_extractor.api import extract
from m13_content_extractor.contracts import ExtractionRequest
from m13_content_extractor.format_detect import detect_format_and_precheck


def _tok(text: str) -> int:
    return max(1, len(text.split()))


@pytest.mark.parametrize(
    "requested_url",
    [
        "https://link.springer.com/content/pdf/10.1007/978-3-030-1_1",
        "https://arxiv.org/pdf/2401.00001",
        "https://repo.edu/files/paper.pdf?dl=1",
    ],
)
def test_pdf_requested_url_with_html_bytes_rejected_as_html_error_page(
    tmp_path: Path,
    requested_url: str,
) -> None:
    html_file = tmp_path / "chapter_1.html"
    body = " ".join(f"word{i}" for i in range(60))
    html_file.write_text(
        "<!doctype html><html><body><main><h1>Chapter Preview</h1>"
        f"<p>{body}</p></main></body></html>",
        encoding="utf-8",
    )
    probe = detect_format_and_precheck(html_file, "text/html; charset=utf-8", requested_url)
    assert probe.rejection_code == "REJECTED_HTML_ERROR_PAGE"

    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        outcome = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("doi:10.1007/ch1"),
                file_path=html_file,
                declared_content_type="text/html; charset=utf-8",
                source_title="Springer Chapter",
                source_kind="academic_paper",
                source_url="https://link.springer.com/chapter/10.1007/978-3-030-1_1",
                requested_url=requested_url,
            ),
            _tok,
        )
    assert outcome.verdict.passed is False
    assert outcome.verdict.verdict_code == "REJECTED_HTML_ERROR_PAGE"
    assert outcome.chunks == ()
    assert outcome.full_markdown is None


@pytest.mark.parametrize(
    "phrase",
    [
        "Buy this article",
        "Access through your institution",
        "Log in via an institution",
        "Rent or buy",
        "Purchase PDF",
    ],
)
def test_academic_paper_short_paywall_stub_rejected_preserving_links(
    tmp_path: Path,
    phrase: str,
) -> None:
    filler = " ".join(f"abstract{i}" for i in range(90))
    html_file = tmp_path / "paywall.html"
    html_file.write_text(
        "<!doctype html><html><body><main><h1>Marine Ascidian Study</h1>"
        f"<p>{filler}</p><div class='paywall'>{phrase}</div>"
        '<a href="/open/preprint.pdf">Preprint</a></main></body></html>',
        encoding="utf-8",
    )
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        outcome = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("doi:10.1000/paywall"),
                file_path=html_file,
                declared_content_type="text/html",
                source_title="Marine Ascidian Study",
                source_kind="academic_paper",
                source_url="https://publisher.example/article/1",
            ),
            _tok,
        )
        log_lines = ctx.logger.log_file.read_text(encoding="utf-8").splitlines()
    assert outcome.verdict.passed is False
    assert outcome.verdict.verdict_code == "REJECTED_HTML_ERROR_PAGE"
    assert outcome.chunks == ()
    assert outcome.full_markdown is None
    assert outcome.linked_documents == ("https://publisher.example/open/preprint.pdf",)
    completed = [
        json.loads(line)
        for line in log_lines
        if json.loads(line)["event"] == "extraction_completed"
    ]
    assert completed[-1]["payload"]["verdict_code"] == "REJECTED_HTML_ERROR_PAGE"
    assert completed[-1]["payload"]["detail"]


def test_long_academic_html_and_web_page_with_paywall_phrase_accepted(tmp_path: Path) -> None:
    long_body = " ".join(f"research{i}" for i in range(1600))
    long_html = tmp_path / "full_paper.html"
    long_html.write_text(
        "<!doctype html><html><body><main><h1>Full Open Paper</h1>"
        f"<p>{long_body}</p><p>Access through your institution</p></main></body></html>",
        encoding="utf-8",
    )
    short_web = tmp_path / "web_page.html"
    short_body = " ".join(f"guide{i}" for i in range(110))
    short_web.write_text(
        "<!doctype html><html><body><main><h1>Guide</h1>"
        f"<p>{short_body}</p><p>Buy this article</p></main></body></html>",
        encoding="utf-8",
    )
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        long_out = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("doi:10.1000/long"),
                file_path=long_html,
                source_title="Full Open Paper",
                source_kind="academic_paper",
            ),
            _tok,
        )
        web_out = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("url:web1"),
                file_path=short_web,
                source_title="Web Guide",
                source_kind="web_page",
            ),
            _tok,
        )
    assert long_out.verdict.passed is True
    assert long_out.verdict.verdict_code == "VALID_EMBEDDED_TEXT"
    assert web_out.verdict.passed is True
    assert web_out.verdict.verdict_code == "VALID_EMBEDDED_TEXT"


def test_extraction_request_requested_url_field() -> None:
    default_req = ExtractionRequest(
        canonical_id=CanonicalSourceId("url:1"),
        file_path=Path("paper.pdf"),
        source_title="Paper",
        source_kind="academic_paper",
    )
    assert default_req.requested_url is None
    with_url = ExtractionRequest(
        canonical_id=CanonicalSourceId("url:2"),
        file_path=Path("paper.pdf"),
        source_title="Paper",
        source_kind="academic_paper",
        requested_url="https://example.org/paper.pdf",
    )
    assert with_url.requested_url == "https://example.org/paper.pdf"
