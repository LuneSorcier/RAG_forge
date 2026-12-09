from pathlib import Path

from m01_quality_gate.api import check_gate
from m01_quality_gate.contracts import GateRequest


def test_python_comment_and_string_statement_are_rejected(tmp_path: Path) -> None:
    sample_file = tmp_path / "sample.py"
    sample_file.write_text('# forbidden\n"""docstring"""\nvalue = 1\n', encoding="utf-8")
    report = check_gate(GateRequest(repo_root=tmp_path))
    rule_ids = {violation.rule_id for violation in report.violations}
    assert "NO_PY_COMMENT" in rule_ids
    assert "NO_PY_STRING_STATEMENT" in rule_ids


def test_config_comments_in_yaml_toml_env_are_rejected(tmp_path: Path) -> None:
    (tmp_path / "cfg.yaml").write_text("key: 1 # yaml comment\n", encoding="utf-8")
    (tmp_path / "cfg.toml").write_text("key = 1 # toml comment\n", encoding="utf-8")
    (tmp_path / "cfg.env").write_text("# env comment\nKEY=val\n", encoding="utf-8")
    report = check_gate(GateRequest(repo_root=tmp_path))
    config_files = {
        violation.file_path
        for violation in report.violations
        if violation.rule_id == "NO_CONFIG_COMMENT"
    }
    assert {"cfg.yaml", "cfg.toml", "cfg.env"} <= config_files


def test_script_comments_rejected_and_shell_hash_operators_accepted(tmp_path: Path) -> None:
    (tmp_path / "bad.bat").write_text("@echo off\nREM nope\necho ok & :: nope\n", encoding="utf-8")
    (tmp_path / "bad.sh").write_text(
        "#!/usr/bin/env bash\n# nope\necho hi\n",
        encoding="utf-8",
    )
    (tmp_path / "good.sh").write_text(
        '#!/usr/bin/env bash\necho $# ${#arr[@]} ${val#prefix} "a # b"\n',
        encoding="utf-8",
    )
    report = check_gate(GateRequest(repo_root=tmp_path))
    script_files = {
        violation.file_path
        for violation in report.violations
        if violation.rule_id == "NO_SCRIPT_COMMENT"
    }
    assert "bad.bat" in script_files
    assert "bad.sh" in script_files
    assert "good.sh" not in script_files


def test_web_asset_comments_are_rejected_while_urls_in_js_strings_pass(tmp_path: Path) -> None:
    (tmp_path / "page.html").write_text("<div><!-- bad --></div>\n", encoding="utf-8")
    (tmp_path / "style.css").write_text("body { /* bad */ color: black; }\n", encoding="utf-8")
    (tmp_path / "bad.js").write_text("const value = 1; // bad\n", encoding="utf-8")
    (tmp_path / "good.js").write_text(
        'const url = "http://127.0.0.1:8765";\nconst pat = /a\\/b/;\n',
        encoding="utf-8",
    )
    report = check_gate(GateRequest(repo_root=tmp_path))
    web_files = {
        violation.file_path
        for violation in report.violations
        if violation.rule_id == "NO_WEB_ASSET_COMMENT"
    }
    assert {"page.html", "style.css", "bad.js"} <= web_files
    assert "good.js" not in web_files
