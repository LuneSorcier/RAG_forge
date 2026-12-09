from pathlib import Path

from m01_quality_gate.contracts import AcceptanceCheck
from m01_quality_gate.runner import (
    run_lock_check,
    run_mypy_check,
    run_pytest_check,
    run_ruff_check,
    run_ruff_format_check,
)
from m01_quality_gate.selftest.comment_checks import clone_clean_repo


def _check_ruff_fault(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c12_ruff_fault")
    target = case / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "api.py"
    target.write_text("import os\n" + target.read_text(encoding="utf-8"), encoding="utf-8")
    hits = run_ruff_check(case, (case / "modules" / "M01_sample_alpha",))
    rules = {item.rule_id for item in hits}
    return AcceptanceCheck(
        sentence="Code that breaks a style rule is rejected",
        passed="RUFF_ERROR" in rules,
        expected="RUFF_ERROR",
        actual=",".join(sorted(rules)) or "none",
    )


def _check_format_fault(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c13_format_fault")
    target = case / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "api.py"
    target.write_text(
        "from m01_sample_alpha.contracts import AlphaValue\n"
        "def build_alpha( amount:int )->AlphaValue: return AlphaValue( amount=amount )\n"
        "def main()->None: return None\n",
        encoding="utf-8",
    )
    hits = run_ruff_format_check(case, (case / "modules" / "M01_sample_alpha",))
    rules = {item.rule_id for item in hits}
    return AcceptanceCheck(
        sentence="Code that is not formatted the standard way is rejected",
        passed="FORMAT_ERROR" in rules,
        expected="FORMAT_ERROR",
        actual=",".join(sorted(rules)) or "none",
    )


def _check_mypy_fault(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c14_mypy_fault")
    target = case / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "api.py"
    target.write_text(
        target.read_text(encoding="utf-8")
        + '\n\ndef wrong_type() -> int:\n    return "not_an_int"\n',
        encoding="utf-8",
    )
    hits = run_mypy_check(case, (case / "modules" / "M01_sample_alpha",))
    rules = {item.rule_id for item in hits}
    return AcceptanceCheck(
        sentence="Code with a type mistake is rejected",
        passed="MYPY_ERROR" in rules,
        expected="MYPY_ERROR",
        actual=",".join(sorted(rules)) or "none",
    )


def _check_pytest_fault(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c15_pytest_fault")
    test_file = case / "modules" / "M01_sample_alpha" / "tests" / "test_alpha.py"
    test_file.write_text(
        "from m01_sample_alpha.api import build_alpha\n\n\n"
        "def test_build_alpha() -> None:\n"
        "    assert build_alpha(3).amount == 999\n",
        encoding="utf-8",
    )
    hits = run_pytest_check(case, (case / "modules" / "M01_sample_alpha",))
    rules = {item.rule_id for item in hits}
    return AcceptanceCheck(
        sentence="A module whose automated tests fail is rejected",
        passed="TEST_FAILURE" in rules,
        expected="TEST_FAILURE",
        actual=",".join(sorted(rules)) or "none",
    )


def _check_lock_drift_fault(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c16_lock_drift")
    pyproject = case / "modules" / "M01_sample_alpha" / "pyproject.toml"
    updated = pyproject.read_text(encoding="utf-8").replace(
        "dependencies = []",
        'dependencies = ["pydantic"]',
    )
    pyproject.write_text(updated, encoding="utf-8")
    hits = run_lock_check(case)
    rules = {item.rule_id for item in hits}
    return AcceptanceCheck(
        sentence="A lock file that no longer matches the module settings is rejected",
        passed="LOCK_DRIFT" in rules,
        expected="LOCK_DRIFT",
        actual=",".join(sorted(rules)) or "none",
    )


def run_tool_checks(fixture_root: Path, tmp_root: Path) -> list[AcceptanceCheck]:
    return [
        _check_ruff_fault(fixture_root, tmp_root),
        _check_format_fault(fixture_root, tmp_root),
        _check_mypy_fault(fixture_root, tmp_root),
        _check_pytest_fault(fixture_root, tmp_root),
        _check_lock_drift_fault(fixture_root, tmp_root),
    ]
