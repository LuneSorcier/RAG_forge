import shutil
from pathlib import Path

import pytest

from m01_quality_gate.api import check_gate, compute_module_tree_hash, dispatch_launch
from m01_quality_gate.contracts import GateRequest


def _copy_clean_repo(dest: Path) -> None:
    ignored = shutil.ignore_patterns(".mypy_cache", ".pytest_cache", ".ruff_cache", "__pycache__")
    shutil.copytree(
        Path(__file__).resolve().parent / "fixtures" / "clean_repo", dest, ignore=ignored
    )


def test_check_gate_passes_on_isolated_clean_repo(tmp_path: Path) -> None:
    copy_root = tmp_path / "clean_copy"
    _copy_clean_repo(copy_root)
    report = check_gate(GateRequest(repo_root=copy_root, module_ids=()))
    assert report.passed is True
    assert report.violations == ()
    assert report.scanned_file_count > 0


def test_check_gate_single_module_target_detects_comment(tmp_path: Path) -> None:
    copy_root = tmp_path / "targeted_repo"
    _copy_clean_repo(copy_root)
    target = copy_root / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "api.py"
    target.write_text("# forbidden\n" + target.read_text(encoding="utf-8"), encoding="utf-8")
    report = check_gate(GateRequest(repo_root=copy_root, module_ids=("M01",)))
    rule_ids = {item.rule_id for item in report.violations}
    assert report.passed is False
    assert "NO_PY_COMMENT" in rule_ids


def test_dispatch_launch_with_no_verb_prints_available_verbs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = dispatch_launch(tmp_path, ())
    captured = capsys.readouterr().out
    assert exit_code == 0
    assert "Available verbs:" in captured


def test_compute_module_tree_hash_matches_normalized_line_endings(tmp_path: Path) -> None:
    copy_a = tmp_path / "lf_repo"
    copy_b = tmp_path / "crlf_repo"
    _copy_clean_repo(copy_a)
    _copy_clean_repo(copy_b)
    target_b = copy_b / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "api.py"
    raw = target_b.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    target_b.write_bytes(raw)
    assert compute_module_tree_hash(copy_a, "M01") == compute_module_tree_hash(copy_b, "M01")
