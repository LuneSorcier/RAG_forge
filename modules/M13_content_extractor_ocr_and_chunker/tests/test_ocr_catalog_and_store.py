import hashlib
from pathlib import Path

import httpx
import pytest

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m13_content_extractor.ocr_catalog import (
    DET_MODEL_SHA256,
    rec_model_sha256,
    resolve_script_for_language,
)
from m13_content_extractor.ocr_store import (
    OcrChecksumError,
    OcrDownloadSpec,
    check_ocr_runtime,
    download_verified_spec,
    fetch_ocr_models,
    ocr_model_status,
)


def test_unavailable_scripts_and_unsupported_latin() -> None:
    assert resolve_script_for_language("bn") == ("bengali", False)
    assert resolve_script_for_language("am") == ("ethiopic", False)
    assert resolve_script_for_language("vi") == ("latin", False)
    assert resolve_script_for_language("yo") == ("latin", False)
    assert resolve_script_for_language("pt") == ("latin", True)
    assert resolve_script_for_language("ja") == ("kana", True)


def test_check_ocr_runtime_ok() -> None:
    status = check_ocr_runtime()
    assert status.ok is True


def test_ocr_model_status_and_download_verified_spec(tmp_path: Path) -> None:
    payload = b"model-bytes"
    sha = hashlib.sha256(payload).hexdigest()

    def _handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=payload)

    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        before = ocr_model_status(ctx, frozenset({"latin", "bengali"}))
        assert before.installed == ()
        assert before.not_installed == ("latin",)
        assert before.unavailable == ("bengali",)

    target = tmp_path / "rec.onnx"
    with httpx.Client(transport=httpx.MockTransport(_handler)) as client:
        download_verified_spec(
            client,
            OcrDownloadSpec(url="https://example.org/rec.onnx", sha256=sha, target_path=target),
        )
        assert target.read_bytes() == payload
        with pytest.raises(OcrChecksumError):
            download_verified_spec(
                client,
                OcrDownloadSpec(
                    url="https://example.org/rec.onnx",
                    sha256="0" * 64,
                    target_path=tmp_path / "bad.onnx",
                ),
            )
        assert not (tmp_path / "bad.part").exists()


def test_download_verified_spec_cleans_part_on_http_error(tmp_path: Path) -> None:
    def _error_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"err")

    with (
        httpx.Client(transport=httpx.MockTransport(_error_handler)) as client,
        pytest.raises(httpx.HTTPStatusError),
    ):
        download_verified_spec(
            client,
            OcrDownloadSpec(
                url="https://example.org/failed.onnx",
                sha256="0" * 64,
                target_path=tmp_path / "failed.onnx",
            ),
        )
    assert not (tmp_path / "failed.part").exists()
    assert not (tmp_path / "failed.onnx").exists()


def test_fetch_ocr_models_downloads_only_requested_scripts(tmp_path: Path) -> None:
    det_bytes = b"det-model"
    el_bytes = b"greek-rec"

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        if "det" in request.url.path:
            return httpx.Response(200, content=det_bytes)
        return httpx.Response(200, content=el_bytes)

    expected_det = hashlib.sha256(det_bytes).hexdigest()
    expected_el = hashlib.sha256(el_bytes).hexdigest()
    assert expected_det != DET_MODEL_SHA256
    assert rec_model_sha256("greek") != expected_el
    with (
        open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx,
        httpx.Client(transport=httpx.MockTransport(_mock_handler)) as client,
    ):
        report = fetch_ocr_models(ctx, frozenset({"bengali"}), client=client)
        assert report.installed == ()
        assert report.unavailable == ("bengali",)
        assert not (ctx.paths.models_dir / "rapidocr" / "latin").exists()
