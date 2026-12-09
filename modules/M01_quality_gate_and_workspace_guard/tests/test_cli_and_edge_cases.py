import hashlib
import sys
from pathlib import Path

import pytest

from m01_quality_gate import judge
from m01_quality_gate.api import accept_modules, create_new_module, main
from m01_quality_gate.contracts import AcceptRequest, NewModuleRequest


def _run_cli(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    cwd: Path,
    argv: list[str],
) -> tuple[int, str]:
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(sys, "argv", ["rag-forge-gate", *argv])
    with pytest.raises(SystemExit) as exc_info:
        main()
    code = exc_info.value.code if isinstance(exc_info.value.code, int) else 1
    return (code, capsys.readouterr().out)


def _seed_existing_m01(repo_root: Path) -> Path:
    mod_dir = repo_root / "modules" / "M01_quality_gate_and_workspace_guard"
    pkg_dir = mod_dir / "src" / "m01_quality_gate"
    tests_dir = mod_dir / "tests"
    logs_dir = mod_dir / "agent-logs"
    for folder in (pkg_dir, tests_dir, logs_dir):
        folder.mkdir(parents=True)
    (mod_dir / "pyproject.toml").write_text('[project]\nname = "sentinel"\n', encoding="utf-8")
    (tests_dir / "acceptance.golden.txt").write_text("[PASS] keep me\n", encoding="utf-8")
    (logs_dir / "01-20261209T000000Z.md").write_text("# Ticket\n01\n", encoding="utf-8")
    return mod_dir


def test_new_module_refuses_existing_module_without_overwriting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod_dir = _seed_existing_m01(tmp_path)
    code, out = _run_cli(
        monkeypatch,
        capsys,
        tmp_path,
        ["new-module", "M01", "quality_gate_and_workspace_guard"],
    )
    assert code == 1
    assert "Module M01 already exists:" in out
    assert "M01_quality_gate_and_workspace_guard" in out
    assert (mod_dir / "pyproject.toml").read_text(encoding="utf-8") == (
        '[project]\nname = "sentinel"\n'
    )
    assert (mod_dir / "tests" / "acceptance.golden.txt").read_text(encoding="utf-8") == (
        "[PASS] keep me\n"
    )
    assert not (mod_dir / "src" / "m01_quality_gate_and_workspace_guard").exists()
    assert len(list((mod_dir / "agent-logs").glob("*.md"))) == 1


@pytest.mark.parametrize(
    "spec_case",
    [
        ("M02", "runtime_config_and_observability", "m02_runtime", "m02-runtime"),
        ("M07", "scholarly_harvesters", "m07_scholarly", "m07-scholarly"),
    ],
)
def test_new_module_produces_spec_package_and_dist_names_for_m02_and_m07(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    spec_case: tuple[str, str, str, str],
) -> None:
    module_id, slug, pkg_name, dist_name = spec_case
    code, _ = _run_cli(monkeypatch, capsys, tmp_path, ["new-module", module_id, slug])
    assert code == 0
    mod_dir = tmp_path / "modules" / f"{module_id}_{slug}"
    assert (mod_dir / "src" / pkg_name / "api.py").is_file()
    mod_toml = (mod_dir / "pyproject.toml").read_text(encoding="utf-8")
    assert f'name = "{dist_name}"' in mod_toml
    assert f'rag-forge-{module_id.lower()} = "{pkg_name}.api:main"' in mod_toml
    assert f'packages = ["src/{pkg_name}"]' in mod_toml

    dup_code, dup_out = _run_cli(monkeypatch, capsys, tmp_path, ["new-module", module_id, slug])
    assert dup_code == 1
    assert f"Module {module_id} already exists:" in dup_out


def test_new_module_rejects_bad_and_mismatched_slugs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    escape_code, escape_out = _run_cli(
        monkeypatch,
        capsys,
        tmp_path,
        ["new-module", "M05", "../../escape_x"],
    )
    assert escape_code == 1
    assert len(escape_out.strip().splitlines()) == 1
    assert not (tmp_path / "escape_x").exists()
    assert not (tmp_path / "modules" / "escape_x").exists()

    mismatch_code, mismatch_out = _run_cli(
        monkeypatch,
        capsys,
        tmp_path,
        ["new-module", "M02", "wrong_slug"],
    )
    assert mismatch_code == 1
    assert "runtime_config_and_observability" in mismatch_out
    assert not (tmp_path / "modules" / "M02_wrong_slug").exists()


@pytest.mark.parametrize(
    "argv",
    [
        ["new-module", "M5", "foo"],
        ["tree-hash", "M5"],
        ["check", "M5"],
        ["accept", "M5"],
    ],
)
def test_commands_reject_malformed_module_id_without_traceback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    code, out = _run_cli(monkeypatch, capsys, tmp_path, argv)
    assert code == 1
    assert len(out.strip().splitlines()) == 1
    assert "M5" in out


@pytest.mark.parametrize(
    ("argv", "expected_id"),
    [
        (["tree-hash", "M99"], "M99"),
        (["check", "M99"], "M99"),
        (["accept", "M17"], "M17"),
    ],
)
def test_unknown_module_id_prints_not_built_for_tree_hash_check_and_accept(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    expected_id: str,
) -> None:
    _seed_existing_m01(tmp_path)
    code, out = _run_cli(monkeypatch, capsys, tmp_path, argv)
    assert code == 1
    assert out.strip() == f"Not available yet: module {expected_id} is not built"
    assert "GATE: PASS" not in out


def _seed_m02_with_valid_golden(tmp_path: Path) -> None:
    created = create_new_module(
        NewModuleRequest(
            repo_root=tmp_path,
            module_id="M02",
            slug="runtime_config_and_observability",
        )
    )
    golden_text = (
        "[PASS] Sample check one\n"
        "[PASS] All automated tests of this module passed\n"
        "[PASS] The run log has entries from this module and does not contain the test key\n"
    )
    (created / "tests" / "acceptance.golden.txt").write_text(golden_text, encoding="utf-8")
    expected_sha = hashlib.sha256(golden_text.encode("utf-8")).hexdigest()
    issues_dir = tmp_path / ".scratch" / "rag-forge" / "issues"
    issues_dir.mkdir(parents=True)
    (issues_dir / "02-runtime-config.md").write_text(
        f"# 02: M02\n\nGolden SHA-256: {expected_sha}\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "bad_payload",
    [
        "{not valid json",
        '[{"unexpected_field": 123}]',
    ],
)
def test_judge_handles_malformed_report_json_without_crashing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    bad_payload: str,
) -> None:
    _seed_m02_with_valid_golden(tmp_path)

    def _fake_selftest(
        repo_root: Path,
        script_name: str,
        tmp_root: Path,
        report_path: Path,
    ) -> tuple[int, str, int, int]:
        _ = (repo_root, script_name, tmp_root)
        report_path.write_text(bad_payload, encoding="utf-8")
        return (1, "bad report", 0, 0)

    def _fake_pytest(repo_root: Path, module_dir: Path) -> tuple[bool, str]:
        _ = (repo_root, module_dir)
        return (True, "1 passed")

    monkeypatch.setattr(judge, "run_selftest_watched", _fake_selftest)
    monkeypatch.setattr(judge, "run_pytest_for_module", _fake_pytest)

    reports = accept_modules(AcceptRequest(repo_root=tmp_path, module_ids=("M02",)))
    out = capsys.readouterr().out
    assert len(reports) == 1
    assert reports[0].passed is False
    assert "[FAIL]" in out
    assert "M02 ACCEPTANCE: FAIL (" in out
