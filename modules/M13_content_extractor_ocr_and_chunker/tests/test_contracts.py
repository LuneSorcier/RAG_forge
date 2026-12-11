from pathlib import Path

import pytest
from pydantic import ValidationError

from m02_runtime.contracts import CanonicalSourceId
from m13_content_extractor.contracts import (
    DEFAULT_MAX_CHUNK_TOKENS,
    ExtractionRequest,
    ExtractionSettings,
)


def test_extraction_settings_defaults() -> None:
    settings = ExtractionSettings()
    assert settings.timeout_seconds == 900.0
    assert settings.min_chars_per_page == 200
    assert settings.ocr_min_page_chars == 20
    assert settings.max_pages == 2000
    assert settings.max_unpacked_bytes == 209715200
    assert settings.max_chunk_tokens == DEFAULT_MAX_CHUNK_TOKENS
    assert settings.chunk_overlap_tokens == 60
    assert settings.ocr_default_script == "latin"
    assert settings.max_linked_documents == 20


def test_extraction_settings_rejects_booleans_and_bad_overlap() -> None:
    with pytest.raises(ValidationError):
        ExtractionSettings.model_validate({"max_pages": True})
    with pytest.raises(ValidationError):
        ExtractionSettings.model_validate({"timeout_seconds": False})
    with pytest.raises(ValidationError):
        ExtractionSettings(max_chunk_tokens=100, chunk_overlap_tokens=100)


def test_extraction_request_frozen_and_validates_title() -> None:
    req = ExtractionRequest(
        canonical_id=CanonicalSourceId("url:1234"),
        file_path=Path("sample.pdf"),
        source_title="Sample Paper",
        source_kind="academic_paper",
    )
    assert req.hint_from_record is False
    with pytest.raises(ValidationError):
        ExtractionRequest(
            canonical_id=CanonicalSourceId("url:1234"),
            file_path=Path("sample.pdf"),
            source_title="   ",
            source_kind="academic_paper",
        )
