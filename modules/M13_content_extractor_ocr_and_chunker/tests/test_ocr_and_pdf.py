from pathlib import Path

from m02_runtime.api import open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m13_content_extractor.api import extract
from m13_content_extractor.contracts import ExtractionRequest


def _fixtures_dir() -> Path:
    return Path(__file__).resolve().parent / "fixtures"


def _tok(text: str) -> int:
    return max(1, len(text))


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def test_query_only_hint_selects_higher_char_script(tmp_path: Path) -> None:
    req = RuntimeOpenRequest(
        repo_root=tmp_path,
        process_kind="selftest",
        cache_root=_repo_root() / ".runtime",
    )
    with open_runtime(req) as ctx:
        out = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("ocr:ru-query"),
                file_path=_fixtures_dir() / "03_scanned_russian.pdf",
                source_title="Russian Query Hint",
                source_kind="academic_paper",
                language_hint="ru",
                hint_from_record=False,
            ),
            _tok,
        )
    assert out.verdict.passed
    assert out.verdict.verdict_code == "VALID_OCR_TEXT"
    assert out.full_markdown is not None
    assert "информация" in out.full_markdown


def test_unsupported_latin_and_unavailable_script_rejected(tmp_path: Path) -> None:
    req = RuntimeOpenRequest(
        repo_root=tmp_path,
        process_kind="selftest",
        cache_root=_repo_root() / ".runtime",
    )
    with open_runtime(req) as ctx:
        res_vi = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("ocr:vi"),
                file_path=_fixtures_dir() / "05_scanned_no_model.pdf",
                source_title="Vietnamese",
                source_kind="academic_paper",
                language_hint="vi",
                hint_from_record=True,
            ),
            _tok,
        )
        res_bn = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("ocr:bn"),
                file_path=_fixtures_dir() / "05_scanned_no_model.pdf",
                source_title="Bengali",
                source_kind="academic_paper",
                language_hint="bn",
                hint_from_record=True,
            ),
            _tok,
        )
    assert res_vi.verdict.verdict_code == "REJECTED_EMPTY_OR_STUB"
    assert res_vi.verdict.detail == "no text recognition model for the latin writing system"
    assert res_bn.verdict.verdict_code == "REJECTED_EMPTY_OR_STUB"
    assert res_bn.verdict.detail == "no text recognition model for the bengali writing system"


def test_query_hint_unavailable_script_on_empty_page(tmp_path: Path) -> None:
    req = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(req) as ctx:
        res_bn = extract(
            ctx,
            ExtractionRequest(
                canonical_id=CanonicalSourceId("ocr:bn-query"),
                file_path=_fixtures_dir() / "05_scanned_no_model.pdf",
                source_title="Bengali Query Hint",
                source_kind="academic_paper",
                language_hint="bn",
                hint_from_record=False,
            ),
            _tok,
        )
    assert res_bn.verdict.verdict_code == "REJECTED_EMPTY_OR_STUB"
    assert res_bn.verdict.detail == "no text recognition model for the bengali writing system"
