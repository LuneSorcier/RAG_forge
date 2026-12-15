import json
import multiprocessing
import tempfile
from pathlib import Path

from pydantic import BaseModel

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import CanonicalSourceId, LogValue
from m13_content_extractor.chunker import chunk_sections
from m13_content_extractor.contracts import (
    MODULE_ID,
    DetectedFormat,
    ExtractionOutcome,
    ExtractionRequest,
    ExtractionSettings,
    IntegrityVerdict,
    TokenCounter,
    VerdictCode,
)
from m13_content_extractor.markdown_sections import DocumentSection, PageSpan
from m13_content_extractor.worker import run_extraction_worker

POLL_INTERVAL_SECONDS: float = 0.05
KILL_JOIN_TIMEOUT_SECONDS: float = 5.0


class _WorkerSpan(BaseModel, frozen=True, extra="forbid"):
    page_number: int | None
    text: str


class _WorkerSection(BaseModel, frozen=True, extra="forbid"):
    heading_path: tuple[str, ...]
    spans: tuple[_WorkerSpan, ...]


class _WorkerResult(BaseModel, frozen=True, extra="forbid"):
    passed: bool
    verdict_code: VerdictCode
    detected_format: DetectedFormat
    page_count: int
    ocr_page_count: int
    extracted_char_count: int
    detail: str | None
    full_markdown: str | None
    linked_documents: tuple[str, ...]
    sections: tuple[_WorkerSection, ...]


def _terminate_child(process: multiprocessing.process.BaseProcess) -> None:
    if process.is_alive():
        process.kill()
    process.join(timeout=KILL_JOIN_TIMEOUT_SECONDS)
    if not process.is_alive():
        process.close()


def _to_document_sections(raw_sections: tuple[_WorkerSection, ...]) -> tuple[DocumentSection, ...]:
    return tuple(
        DocumentSection(
            heading_path=sec.heading_path,
            spans=tuple(PageSpan(page_number=sp.page_number, text=sp.text) for sp in sec.spans),
        )
        for sec in raw_sections
    )


def _timeout_outcome(
    context: RuntimeContext,
    request: ExtractionRequest,
    timeout_seconds: float,
) -> ExtractionOutcome:
    context.logger.event(
        MODULE_ID,
        "WARNING",
        "extraction_timeout",
        {"canonical_id": str(request.canonical_id), "timeout_seconds": timeout_seconds},
    )
    return ExtractionOutcome(
        canonical_id=request.canonical_id,
        verdict=IntegrityVerdict(
            passed=False,
            verdict_code="REJECTED_EXTRACTION_TIMEOUT",
            detected_format="unknown",
            page_count=0,
            ocr_page_count=0,
            extracted_char_count=0,
            detail=f"Extraction exceeded {timeout_seconds} seconds",
        ),
    )


def _corrupt_outcome(
    context: RuntimeContext,
    request: ExtractionRequest,
    detail: str,
) -> ExtractionOutcome:
    context.logger.event(
        MODULE_ID,
        "WARNING",
        "extraction_failed",
        {"canonical_id": str(request.canonical_id), "detail": detail},
    )
    return ExtractionOutcome(
        canonical_id=request.canonical_id,
        verdict=IntegrityVerdict(
            passed=False,
            verdict_code="REJECTED_CORRUPT_FILE",
            detected_format="unknown",
            page_count=0,
            ocr_page_count=0,
            extracted_char_count=0,
            detail=detail,
        ),
    )


def _log_extraction_result(
    context: RuntimeContext,
    canonical_id: CanonicalSourceId,
    result: _WorkerResult,
    chunk_count: int,
) -> None:
    payload: dict[str, LogValue] = {
        "canonical_id": str(canonical_id),
        "verdict_code": result.verdict_code,
        "detected_format": result.detected_format,
        "page_count": result.page_count,
        "ocr_page_count": result.ocr_page_count,
        "chunk_count": chunk_count,
    }
    if result.detail is not None:
        payload["detail"] = result.detail
    context.logger.event(
        MODULE_ID, "INFO" if result.passed else "WARNING", "extraction_completed", payload
    )


def _to_integrity_verdict(result: _WorkerResult) -> IntegrityVerdict:
    return IntegrityVerdict(
        passed=result.passed,
        verdict_code=result.verdict_code,
        detected_format=result.detected_format,
        page_count=result.page_count,
        ocr_page_count=result.ocr_page_count,
        extracted_char_count=result.extracted_char_count,
        detail=result.detail,
    )


def _build_outcome(
    context: RuntimeContext,
    request: ExtractionRequest,
    settings: ExtractionSettings,
    token_counter: TokenCounter,
    result: _WorkerResult,
) -> ExtractionOutcome:
    chunks = (
        chunk_sections(
            request.canonical_id,
            _to_document_sections(result.sections),
            token_counter,
            settings.max_chunk_tokens,
            settings.chunk_overlap_tokens,
        )
        if result.passed
        else ()
    )
    _log_extraction_result(context, request.canonical_id, result, len(chunks))
    return ExtractionOutcome(
        canonical_id=request.canonical_id,
        verdict=_to_integrity_verdict(result),
        full_markdown=result.full_markdown if result.passed else None,
        chunks=chunks,
        linked_documents=result.linked_documents,
    )


def _wait_for_child(
    context: RuntimeContext,
    process: multiprocessing.process.BaseProcess,
    timeout_seconds: float,
) -> bool:
    started = context.clock.monotonic()
    process.start()
    try:
        while process.is_alive():
            if context.cancel.is_cancelled():
                context.cancel.raise_if_cancelled()
            if context.clock.monotonic() - started >= timeout_seconds:
                return False
            process.join(timeout=POLL_INTERVAL_SECONDS)
        process.join(timeout=KILL_JOIN_TIMEOUT_SECONDS)
    finally:
        _terminate_child(process)
    return True


def extract_in_child_process(
    context: RuntimeContext,
    request: ExtractionRequest,
    token_counter: TokenCounter,
) -> ExtractionOutcome:
    context.cancel.raise_if_cancelled()
    settings = context.section("extraction", ExtractionSettings)
    spawn_ctx = multiprocessing.get_context("spawn")
    with tempfile.TemporaryDirectory(prefix="m13-extract-") as tmp_dir:
        tmp_path = Path(tmp_dir)
        job_path = tmp_path / "job.json"
        result_path = tmp_path / "result.json"
        job_payload = {
            "file_path": str(request.file_path),
            "models_dir": str(context.paths.models_dir),
            "settings": settings.model_dump(mode="json"),
            "declared_content_type": request.declared_content_type,
            "source_kind": request.source_kind,
            "source_url": request.source_url,
            "requested_url": request.requested_url,
            "language_hint": request.language_hint,
            "hint_from_record": request.hint_from_record,
        }
        job_path.write_text(json.dumps(job_payload, ensure_ascii=False), encoding="utf-8")
        process = spawn_ctx.Process(
            target=run_extraction_worker,
            args=(str(job_path), str(result_path)),
        )
        if not _wait_for_child(context, process, settings.timeout_seconds):
            return _timeout_outcome(context, request, settings.timeout_seconds)
        if not result_path.is_file():
            return _corrupt_outcome(context, request, "Extraction child exited without result")
        parsed = _WorkerResult.model_validate_json(result_path.read_text(encoding="utf-8"))
        return _build_outcome(context, request, settings, token_counter, parsed)
