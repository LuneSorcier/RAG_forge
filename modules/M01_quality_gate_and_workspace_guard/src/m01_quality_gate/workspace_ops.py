import json
import re
import secrets
import shutil
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Self

from m01_quality_gate.agent_log_rules import redact_secrets
from m01_quality_gate.contracts import NewModuleRequest
from m01_quality_gate.discovery import (
    MODULE_ID_PATTERN,
    compute_tree_hash,
    find_module_dir,
    iter_tracked_files,
)

HATCHLING_VERSION: str = "1.33.0"
MODULE_SLUG_PATTERN: re.Pattern[str] = re.compile(r"^[a-z0-9_]+$")
SPEC_MODULE_NAMES: MappingProxyType[str, tuple[str, str]] = MappingProxyType(
    {
        "M02": ("runtime_config_and_observability", "m02_runtime"),
        "M03": ("llm_gateway", "m03_llm_gateway"),
        "M04": ("embedding_engine", "m04_embeddings"),
        "M05": ("semantic_query_planner", "m05_query_planner"),
        "M06": ("harvest_core", "m06_harvest_core"),
        "M07": ("scholarly_harvesters", "m07_scholarly"),
        "M08": ("book_archive_harvesters", "m08_books_archives"),
        "M09": ("community_web_harvesters", "m09_community_web"),
        "M10": ("dedup_and_acquisition_planner", "m10_acquisition_planner"),
        "M11": ("staging_guard_and_downloader", "m11_staging_guard"),
        "M12": ("extended_access_adapter", "m12_extended_access"),
        "M13": ("content_extractor_ocr_and_chunker", "m13_content_extractor"),
        "M14": ("knowledge_pack_store", "m14_knowledge_store"),
        "M15": ("pipeline_orchestrator", "m15_pipeline"),
        "M16": ("headless_cli", "m16_cli"),
        "M17": ("local_web_ui", "m17_web_ui"),
        "M18": ("local_mcp_query_server", "m18_mcp_server"),
    }
)
CLEAN_COPY_RUNTIME_DIRS: tuple[str, ...] = (
    "app-runtime-logs",
    ".staging",
    ".runtime",
    "knowledge-bases",
)
SEED_CONTRACTS_BODY: str = (
    "from pydantic import BaseModel\n\n\n"
    'class ModuleStatus(BaseModel, frozen=True, extra="forbid"):\n'
    "    ready: bool = True\n"
)


class WorkspaceCommandError(ValueError):
    @classmethod
    def invalid_module_id(cls, module_id: str) -> Self:
        return cls(f"Invalid module id '{module_id}': must match ^M\\d{{2}}$")

    @classmethod
    def invalid_slug(cls, slug: str) -> Self:
        return cls(f"Invalid module slug '{slug}': must match ^[a-z0-9_]+$")

    @classmethod
    def already_exists(cls, module_id: str, folder: str) -> Self:
        return cls(f"Module {module_id} already exists: {folder}")

    @classmethod
    def unsupported_module(cls, module_id: str) -> Self:
        return cls(f"Unsupported module id '{module_id}': expected M02-M18")

    @classmethod
    def slug_mismatch(cls, module_id: str, slug: str, expected_slug: str) -> Self:
        return cls(f"Invalid slug '{slug}' for {module_id}: expected '{expected_slug}'")


def _format_utc_stamp() -> str:
    return datetime.now(tz=UTC).strftime("%Y%m%dT%H%M%SZ")


def _format_utc_iso() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def emit_runtime_log(
    repo_root: Path,
    process_kind: str,
    event: str,
    payload: Mapping[str, str | int | float | bool | None],
) -> Path:
    now = datetime.now(tz=UTC)
    date_dir = repo_root / "app-runtime-logs" / now.strftime("%Y-%m-%d")
    date_dir.mkdir(parents=True, exist_ok=True)
    run_id = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{process_kind}-{secrets.token_hex(2)}"
    log_path = date_dir / f"{run_id}.jsonl"
    record = {
        "ts_utc": _format_utc_iso(),
        "run_id": run_id,
        "job_id": None,
        "process": process_kind,
        "module_id": "M01",
        "level": "INFO",
        "event": event,
        "payload": dict(payload),
    }
    line = redact_secrets(json.dumps(record, sort_keys=True))
    log_path.write_text(f"{line}\n", encoding="utf-8")
    return log_path


def _render_module_pyproject(module_num: str, pkg_name: str, dist_name: str) -> str:
    return (
        f'[project]\nname = "{dist_name}"\nversion = "0.1.0"\n'
        f'requires-python = "==3.12.*"\ndependencies = ["pydantic"]\n\n'
        f'[project.scripts]\nrag-forge-m{module_num} = "{pkg_name}.api:main"\n\n'
        f'[build-system]\nrequires = ["hatchling=={HATCHLING_VERSION}"]\n'
        f'build-backend = "hatchling.build"\n\n'
        f'[tool.hatch.build.targets.wheel]\npackages = ["src/{pkg_name}"]\n'
    )


def _render_seed_agent_log(module_num: str, tree_hash: str) -> str:
    return (
        f"# Ticket\n\n{module_num}\n\n"
        "# Summary\n\nScaffolded module folder structure.\n\n"
        "# Files Changed\n\nInitial module scaffold.\n\n"
        "# Gate Result\n\npending\n\n"
        "# Acceptance Result\n\npending\n\n"
        f"# Source Tree Hash\n\n{tree_hash}\n\n"
        "# Open Issues\n\nNone.\n"
    )


def _write_module_source_files(src_pkg: Path) -> None:
    (src_pkg / "__init__.py").write_text("", encoding="utf-8")
    (src_pkg / "py.typed").write_text("", encoding="utf-8")
    (src_pkg / "contracts.py").write_text(SEED_CONTRACTS_BODY, encoding="utf-8")
    (src_pkg / "api.py").write_text("def main() -> None:\n    return None\n", encoding="utf-8")
    (src_pkg / "selftest.py").write_text(
        "def run_self_test() -> None:\n    return None\n",
        encoding="utf-8",
    )


def _validate_new_module(request: NewModuleRequest) -> tuple[str, str, str]:
    match = MODULE_ID_PATTERN.fullmatch(request.module_id)
    if match is None:
        raise WorkspaceCommandError.invalid_module_id(request.module_id)
    if MODULE_SLUG_PATTERN.fullmatch(request.slug) is None:
        raise WorkspaceCommandError.invalid_slug(request.slug)
    existing = find_module_dir(request.repo_root, request.module_id)
    if existing is not None:
        rel_folder = existing.relative_to(request.repo_root).as_posix()
        raise WorkspaceCommandError.already_exists(request.module_id, rel_folder)
    spec_names = SPEC_MODULE_NAMES.get(request.module_id)
    if spec_names is None:
        raise WorkspaceCommandError.unsupported_module(request.module_id)
    expected_slug, pkg_name = spec_names
    if request.slug != expected_slug:
        raise WorkspaceCommandError.slug_mismatch(request.module_id, request.slug, expected_slug)
    return (match.group(1), pkg_name, pkg_name.replace("_", "-"))


def scaffold_new_module(request: NewModuleRequest) -> Path:
    module_num, pkg_name, dist_name = _validate_new_module(request)
    module_dir = request.repo_root / "modules" / f"{request.module_id}_{request.slug}"
    src_pkg = module_dir / "src" / pkg_name
    tests_dir = module_dir / "tests"
    logs_dir = module_dir / "agent-logs"
    for folder in (src_pkg, tests_dir, logs_dir):
        folder.mkdir(parents=True, exist_ok=True)
    (module_dir / "pyproject.toml").write_text(
        _render_module_pyproject(module_num, pkg_name, dist_name),
        encoding="utf-8",
    )
    _write_module_source_files(src_pkg)
    (tests_dir / "acceptance.golden.txt").write_bytes(b"")
    tree_hash = compute_tree_hash(request.repo_root, module_dir)
    log_file = logs_dir / f"{module_num}-{_format_utc_stamp()}.md"
    log_file.write_text(_render_seed_agent_log(module_num, tree_hash), encoding="utf-8")
    return module_dir


def run_clean_copy(repo_root: Path, destination: Path) -> int:
    tracked = iter_tracked_files(repo_root)
    destination.mkdir(parents=True, exist_ok=True)
    copied = 0
    for src_file in tracked:
        rel_path = src_file.relative_to(repo_root)
        target_file = destination / rel_path
        target_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, target_file)
        copied += 1
    for runtime_name in CLEAN_COPY_RUNTIME_DIRS:
        (destination / runtime_name).mkdir(parents=True, exist_ok=True)
    sys.stdout.write("Knowledge Packs are not copied. Copy a pack folder separately to share it.\n")
    return copied
