import platform
import sys
from typing import Literal

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import LANGUAGE_SCRIPT, ConfigInvalid, LogLevel, ScriptName
from m03_llm_gateway.api import build_gateway
from m04_embeddings.api import build_engine, fetch_model
from m04_embeddings.contracts import EmbeddingModelUnavailable
from m05_query_planner.contracts import BriefSettings
from m12_extended_access.api import install_browser, is_configured, only_non_browser_sources
from m13_content_extractor.api import check_ocr_runtime, fetch_ocr_models, ocr_model_status
from m14_knowledge_store.api import check_sqlite_capabilities
from m15_pipeline.contracts import (
    MODULE_ID,
    DoctorCheck,
    DoctorCheckName,
    DoctorCommand,
    DoctorReport,
)

type ExtendedState = Literal["configured", "unconfigured", "invalid"]

SUPPORTED_PYTHON: tuple[int, int] = (3, 12)
PROVISION_FIX: str = "run: run.bat provision"


def _check(name: DoctorCheckName, what: str, fix: str | None) -> DoctorCheck:
    if fix is None:
        return DoctorCheck(name=name, ok=True, detail=f"OK: {what}")
    return DoctorCheck(name=name, ok=False, detail=f"MISSING: {what}. Fix: {fix}")


def _search_scripts(context: RuntimeContext) -> frozenset[ScriptName]:
    languages = context.section("brief", BriefSettings).search_languages
    return frozenset(LANGUAGE_SCRIPT[language] for language in languages)


def _python_check() -> DoctorCheck:
    version = platform.python_version()
    supported = sys.version_info[:2] == SUPPORTED_PYTHON
    fix = None if supported else "start the app with run.bat so it uses its own Python 3.12"
    return _check("python_runtime", f"Python {version}", fix)


def _sqlite_checks() -> tuple[DoctorCheck, DoctorCheck]:
    capabilities = check_sqlite_capabilities()
    fix = "use a supported computer type (Windows, macOS or Linux on x86-64 or arm64)"
    return (
        _check(
            "sqlite_fulltext",
            "keyword search (SQLite FTS5)",
            None if capabilities.fts5_available else fix,
        ),
        _check(
            "sqlite_vector",
            "meaning-based search (sqlite-vec)",
            None if capabilities.vec_available else fix,
        ),
    )


def _embedding_check(context: RuntimeContext) -> DoctorCheck:
    try:
        engine = build_engine(context)
    except EmbeddingModelUnavailable as error:
        return _check("embedding_model", str(error), PROVISION_FIX)
    return _check("embedding_model", f"embedding model {engine.model_id}", None)


def _ocr_check(context: RuntimeContext) -> DoctorCheck:
    runtime = check_ocr_runtime()
    report = ocr_model_status(context, _search_scripts(context))
    missing = ", ".join(report.not_installed) or "none"
    no_model = ", ".join(report.unavailable) or "none"
    what = f"text recognition models; not installed: {missing}; no model exists: {no_model}"
    if not runtime.ok:
        return _check("ocr_models", what, runtime.detail or "Linux: install libgl1")
    return _check("ocr_models", what, PROVISION_FIX if report.not_installed else None)


def _ai_check(context: RuntimeContext) -> DoctorCheck:
    reachable = build_gateway(context).ping()
    fix = "start Ollama or run: rag-forge init to choose another AI service"
    return _check("ai_service", "AI service reachable", None if reachable else fix)


def _staging_check(context: RuntimeContext) -> DoctorCheck:
    staging_dir = context.paths.staging_dir
    leftovers = (
        sum(1 for entry in staging_dir.iterdir() if entry.is_file()) if staging_dir.is_dir() else 0
    )
    fix = "close programs using the raw file; the next build deletes it"
    return _check("staging_empty", f"{leftovers} raw files waiting", fix if leftovers else None)


def _browser_check(context: RuntimeContext) -> DoctorCheck:
    browsers_dir = context.paths.browsers_dir
    installed = browsers_dir.is_dir() and any(
        entry.is_dir() and (entry / "INSTALLATION_COMPLETE").is_file()
        for entry in browsers_dir.glob("chromium-*")
    )
    fix = "run: run.bat m12 install-browser"
    return _check("browser", "automation browser for extended access", None if installed else fix)


def _extended_state(context: RuntimeContext) -> ExtendedState:
    try:
        if not is_configured(context):
            return "unconfigured"
        return "unconfigured" if only_non_browser_sources(context) else "configured"
    except ConfigInvalid as error:
        context.logger.event(MODULE_ID, "WARNING", "extended_config_invalid", {"error": str(error)})
        return "invalid"


def _browser_checks(context: RuntimeContext, state: ExtendedState) -> tuple[DoctorCheck, ...]:
    if state == "invalid":
        fix = "fix config/extended_sources_config.yaml"
        return (_check("browser", "extended access settings are invalid", fix),)
    return (_browser_check(context),) if state == "configured" else ()


def _provision_browser(context: RuntimeContext) -> None:
    try:
        report = install_browser(context)
    except OSError as error:
        context.logger.event(
            MODULE_ID, "WARNING", "provision_browser_failed", {"error": str(error)}
        )
        return
    level: LogLevel = "INFO" if report.ok else "WARNING"
    context.logger.event(
        MODULE_ID, level, "provision_browser_finished", {"ok": report.ok, "detail": report.detail}
    )


def _provision(context: RuntimeContext, *, configured: bool) -> None:
    if configured:
        _provision_browser(context)
    try:
        fetch_model(context)
    except EmbeddingModelUnavailable as error:
        context.logger.event(MODULE_ID, "WARNING", "provision_model_failed", {"error": str(error)})
    try:
        report = fetch_ocr_models(context, _search_scripts(context))
    except (OSError, ValueError, RuntimeError) as error:
        context.logger.event(MODULE_ID, "WARNING", "provision_ocr_failed", {"error": str(error)})
        return
    context.logger.event(
        MODULE_ID, "INFO", "provision_finished", {"ocr_installed": len(report.installed)}
    )


def run_doctor(context: RuntimeContext, command: DoctorCommand) -> DoctorReport:
    state = _extended_state(context)
    if command.provision:
        _provision(context, configured=state == "configured")
    checks = (
        _python_check(),
        *_sqlite_checks(),
        _embedding_check(context),
        _ocr_check(context),
        _ai_check(context),
        _staging_check(context),
        *_browser_checks(context, state),
    )
    for check in checks:
        context.logger.event(
            MODULE_ID,
            "INFO" if check.ok else "WARNING",
            "doctor_check",
            {"name": check.name, "ok": check.ok, "detail": check.detail},
        )
    return DoctorReport(checks=checks)
