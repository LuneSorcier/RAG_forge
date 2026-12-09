from pathlib import Path

from m01_quality_gate.agent_log_rules import check_agent_logs
from m01_quality_gate.contracts import AcceptanceCheck
from m01_quality_gate.discovery import iter_tracked_files
from m01_quality_gate.import_rules import check_import_contracts
from m01_quality_gate.layout_rules import check_module_layout, check_readability_limits
from m01_quality_gate.selftest.comment_checks import clone_clean_repo
from m01_quality_gate.state_rules import check_shared_mutable_state


def _check_module_layout_fault(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    bad_name_case = clone_clean_repo(fixture_root, tmp_root, "c07a_bad_name")
    (bad_name_case / "modules" / "bad_folder").mkdir(parents=True)
    name_hits = check_module_layout(
        bad_name_case, iter_tracked_files(bad_name_case), (), check_root=True
    )
    missing_case = clone_clean_repo(fixture_root, tmp_root, "c07b_missing_part")
    (
        missing_case / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "py.typed"
    ).unlink()
    missing_hits = check_module_layout(
        missing_case, iter_tracked_files(missing_case), (), check_root=True
    )
    has_name = any(item.rule_id == "MODULE_LAYOUT" for item in name_hits)
    has_missing = any(item.rule_id == "MODULE_LAYOUT" for item in missing_hits)
    return AcceptanceCheck(
        sentence="A module folder with a wrong name or a missing part is rejected",
        passed=has_name and has_missing,
        expected="bad_name=True,missing_part=True",
        actual=f"bad_name={has_name},missing_part={has_missing}",
    )


def _check_higher_module_import(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c08_higher_import")
    target = case / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "api.py"
    target.write_text(
        "from m02_sample_beta.api import build_beta_amount\n\n\n"
        "def main() -> None:\n"
        "    _ = build_beta_amount(1)\n",
        encoding="utf-8",
    )
    hits = check_import_contracts(case, iter_tracked_files(case), ())
    rules = {item.rule_id for item in hits}
    return AcceptanceCheck(
        sentence="Code that uses a module built later in the order is rejected",
        passed="IMPORT_CONTRACT" in rules,
        expected="IMPORT_CONTRACT",
        actual=",".join(sorted(rules)) or "none",
    )


def _check_shared_mutable_state(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c09_mutable_state")
    target = case / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "api.py"
    target.write_text(
        target.read_text(encoding="utf-8") + "\nSHARED_CACHE: list[str] = []\n",
        encoding="utf-8",
    )
    hits = check_shared_mutable_state(case, iter_tracked_files(case), ())
    rules = {item.rule_id for item in hits}
    return AcceptanceCheck(
        sentence="A changeable value shared at module level is rejected",
        passed="NO_SHARED_MUTABLE_STATE" in rules,
        expected="NO_SHARED_MUTABLE_STATE",
        actual=",".join(sorted(rules)) or "none",
    )


def _check_readability_limits(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    long_file_case = clone_clean_repo(fixture_root, tmp_root, "c10a_long_file")
    long_file = (
        long_file_case / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "big.py"
    )
    long_file.write_text(
        "\n".join(f"VALUE_{idx:03d}: int = {idx}" for idx in range(305)) + "\n", encoding="utf-8"
    )
    file_hits = check_readability_limits(long_file_case, iter_tracked_files(long_file_case), ())
    long_func_case = clone_clean_repo(fixture_root, tmp_root, "c10b_long_func")
    long_func = (
        long_func_case / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "tall.py"
    )
    body_lines = "\n".join("    total += 1" for _ in range(42))
    long_func.write_text(
        f"def tall_func() -> int:\n    total = 0\n{body_lines}\n    return total\n",
        encoding="utf-8",
    )
    func_hits = check_readability_limits(long_func_case, iter_tracked_files(long_func_case), ())
    has_file = any(item.rule_id == "READABILITY_LIMITS" for item in file_hits)
    has_func = any(item.rule_id == "READABILITY_LIMITS" for item in func_hits)
    return AcceptanceCheck(
        sentence="A file over 300 lines or a function over 40 lines is rejected",
        passed=has_file and has_func,
        expected="long_file=True,long_func=True",
        actual=f"long_file={has_file},long_func={has_func}",
    )


def _check_stale_agent_log(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c11_stale_log")
    target = case / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "api.py"
    target.write_text(
        target.read_text(encoding="utf-8") + "\n\ndef extra_value() -> int:\n    return 1\n",
        encoding="utf-8",
    )
    hits = check_agent_logs(case, ())
    rules = {item.rule_id for item in hits}
    return AcceptanceCheck(
        sentence="An AI work log that no longer matches the module's code is rejected",
        passed="AGENT_LOG_CURRENT" in rules,
        expected="AGENT_LOG_CURRENT",
        actual=",".join(sorted(rules)) or "none",
    )


def run_structure_checks(fixture_root: Path, tmp_root: Path) -> list[AcceptanceCheck]:
    return [
        _check_module_layout_fault(fixture_root, tmp_root),
        _check_higher_module_import(fixture_root, tmp_root),
        _check_shared_mutable_state(fixture_root, tmp_root),
        _check_readability_limits(fixture_root, tmp_root),
        _check_stale_agent_log(fixture_root, tmp_root),
    ]
