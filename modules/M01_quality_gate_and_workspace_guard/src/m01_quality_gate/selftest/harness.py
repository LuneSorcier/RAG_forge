import json
from pathlib import Path

from m01_quality_gate.selftest.comment_checks import run_comment_checks
from m01_quality_gate.selftest.structure_checks import run_structure_checks
from m01_quality_gate.selftest.tool_checks import run_tool_checks
from m01_quality_gate.selftest.workspace_checks import GateRunner, run_workspace_checks


def _resolve_clean_repo_fixture(repo_root: Path) -> Path:
    return (
        repo_root
        / "modules"
        / "M01_quality_gate_and_workspace_guard"
        / "tests"
        / "fixtures"
        / "clean_repo"
    )


def run_m01_selftest(
    repo_root: Path,
    tmp_root: Path,
    report_path: Path,
    gate_runner: GateRunner,
) -> int:
    fixture_root = _resolve_clean_repo_fixture(repo_root)
    work_dir = tmp_root / "m01_cases"
    work_dir.mkdir(parents=True, exist_ok=True)
    checks = [
        *run_comment_checks(fixture_root, work_dir),
        *run_structure_checks(fixture_root, work_dir),
        *run_tool_checks(fixture_root, work_dir),
        *run_workspace_checks(fixture_root, work_dir, gate_runner),
    ]
    serialized = [item.model_dump(mode="json") for item in checks]
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(serialized, indent=2), encoding="utf-8")
    return 0 if all(item.passed for item in checks) else 1
