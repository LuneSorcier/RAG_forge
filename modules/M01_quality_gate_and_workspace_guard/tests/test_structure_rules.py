from pathlib import Path

from m01_quality_gate.api import check_gate, compute_module_tree_hash
from m01_quality_gate.contracts import GateRequest


def _make_minimal_module(repo_root: Path, module_id: str, slug: str, pkg: str) -> Path:
    mod_dir = repo_root / "modules" / f"{module_id}_{slug}"
    src_pkg = mod_dir / "src" / pkg
    tests_dir = mod_dir / "tests"
    logs_dir = mod_dir / "agent-logs"
    src_pkg.mkdir(parents=True)
    tests_dir.mkdir(parents=True)
    logs_dir.mkdir(parents=True)
    dist_name = pkg.replace("_", "-")
    (mod_dir / "pyproject.toml").write_text(
        f'[project]\nname = "{dist_name}"\nversion = "0.1.0"\n'
        'requires-python = "==3.12.*"\ndependencies = ["pydantic"]\n',
        encoding="utf-8",
    )
    (src_pkg / "__init__.py").write_text("", encoding="utf-8")
    (src_pkg / "py.typed").write_text("", encoding="utf-8")
    (src_pkg / "contracts.py").write_text(
        "from pydantic import BaseModel\n\n"
        'class SampleItem(BaseModel, frozen=True, extra="forbid"):\n'
        "    title: str\n",
        encoding="utf-8",
    )
    (src_pkg / "api.py").write_text("def run_task() -> int:\n    return 1\n", encoding="utf-8")
    (tests_dir / "acceptance.golden.txt").write_text("[PASS] ok\n", encoding="utf-8")
    return mod_dir


def _write_agent_log(mod_dir: Path, tree_hash: str, extra: str = "") -> None:
    content = (
        "# Ticket\n01\n\n# Summary\nok\n\n# Files Changed\napi.py\n\n"
        "# Gate Result\nPASS\n\n# Acceptance Result\nPASS\n\n"
        f"# Source Tree Hash\n{tree_hash}\n\n# Open Issues\nnone\n{extra}"
    )
    (mod_dir / "agent-logs" / "01-20261209T000000Z.md").write_text(content, encoding="utf-8")


def test_module_layout_and_tree_hash_detect_missing_and_bad_names(tmp_path: Path) -> None:
    mod_dir = _make_minimal_module(tmp_path, "M01", "alpha_one", "m01_alpha_one")
    tree_hash = compute_module_tree_hash(tmp_path, "M01")
    _write_agent_log(mod_dir, tree_hash)
    (tmp_path / "stray.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "modules" / "bad_folder").mkdir(parents=True)
    report = check_gate(GateRequest(repo_root=tmp_path))
    layout_rules = [v for v in report.violations if v.rule_id == "MODULE_LAYOUT"]
    assert len(layout_rules) >= 2


def test_import_contract_blocks_later_module_private_and_dynamic(tmp_path: Path) -> None:
    mod1 = _make_minimal_module(tmp_path, "M01", "alpha_one", "m01_alpha_one")
    mod2 = _make_minimal_module(tmp_path, "M02", "beta_two", "m02_beta_two")
    (mod1 / "src" / "m01_alpha_one" / "api.py").write_text(
        "import importlib\nfrom m02_beta_two.contracts import SampleItem\n\n"
        "def run_task() -> object:\n"
        '    return importlib.import_module("json") or SampleItem(title="x")\n',
        encoding="utf-8",
    )
    _write_agent_log(mod1, compute_module_tree_hash(tmp_path, "M01"))
    _write_agent_log(mod2, compute_module_tree_hash(tmp_path, "M02"))
    report = check_gate(GateRequest(repo_root=tmp_path))
    import_violations = [v for v in report.violations if v.rule_id == "IMPORT_CONTRACT"]
    assert len(import_violations) >= 2


def test_shared_mutable_state_readability_and_stale_agent_log(tmp_path: Path) -> None:
    mod3 = _make_minimal_module(tmp_path, "M03", "gamma_three", "m03_gamma_three")
    long_body = "\n".join(f"    step_{idx} = {idx}" for idx in range(42))
    (mod3 / "src" / "m03_gamma_three" / "api.py").write_text(
        'CACHE: list[str] = []\nPATH_VAL = ".staging/file.bin"\n\n'
        f"def fn() -> int:\n{long_body}\n    return 1\n",
        encoding="utf-8",
    )
    _write_agent_log(mod3, "0" * 64, extra="leaked sk-1234567890abcdef\n")
    report = check_gate(GateRequest(repo_root=tmp_path))
    found_rules = {v.rule_id for v in report.violations}
    assert "NO_SHARED_MUTABLE_STATE" in found_rules
    assert "READABILITY_LIMITS" in found_rules
    assert "AGENT_LOG_CURRENT" in found_rules
