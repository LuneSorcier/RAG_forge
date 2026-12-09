import json
import secrets
import shutil
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from m01_quality_gate.agent_log_rules import redact_secrets
from m01_quality_gate.contracts import NewModuleRequest
from m01_quality_gate.discovery import (
    MODULE_ID_PATTERN,
    compute_tree_hash,
    iter_tracked_files,
)

HATCHLING_VERSION: str = "1.33.0"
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


def scaffold_new_module(request: NewModuleRequest) -> Path:
    match = MODULE_ID_PATTERN.match(request.module_id)
    if match is None:
        raise ValueError(request.module_id)
    module_num = match.group(1)
    pkg_name = f"m{module_num}_{request.slug}"
    dist_name = pkg_name.replace("_", "-")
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
