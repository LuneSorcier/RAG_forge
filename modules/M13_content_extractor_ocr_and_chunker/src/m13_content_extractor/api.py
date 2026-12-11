from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import ScriptName
from m13_content_extractor.cli import run_cli
from m13_content_extractor.contracts import (
    ExtractionOutcome,
    ExtractionRequest,
    OcrModelReport,
    OcrRuntimeStatus,
    TokenCounter,
)
from m13_content_extractor.ocr_store import (
    check_ocr_runtime as _check_ocr_runtime,
)
from m13_content_extractor.ocr_store import (
    fetch_ocr_models as _fetch_ocr_models,
)
from m13_content_extractor.ocr_store import (
    ocr_model_status as _ocr_model_status,
)
from m13_content_extractor.process_runner import extract_in_child_process

__all__ = (
    "check_ocr_runtime",
    "extract",
    "fetch_ocr_models",
    "main",
    "ocr_model_status",
)


def extract(
    context: RuntimeContext,
    request: ExtractionRequest,
    token_counter: TokenCounter,
) -> ExtractionOutcome:
    return extract_in_child_process(context, request, token_counter)


def fetch_ocr_models(
    context: RuntimeContext,
    scripts: frozenset[ScriptName],
) -> OcrModelReport:
    return _fetch_ocr_models(context, scripts)


def ocr_model_status(
    context: RuntimeContext,
    scripts: frozenset[ScriptName],
) -> OcrModelReport:
    return _ocr_model_status(context, scripts)


def check_ocr_runtime() -> OcrRuntimeStatus:
    return _check_ocr_runtime()


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
