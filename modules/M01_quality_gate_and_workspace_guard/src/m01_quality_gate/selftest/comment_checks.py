import shutil
from pathlib import Path

from m01_quality_gate.comment_rules import scan_file_comments
from m01_quality_gate.contracts import AcceptanceCheck

FIXTURE_IGNORE_PATTERNS: tuple[str, ...] = (
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
)


def clone_clean_repo(fixture_root: Path, tmp_root: Path, case_name: str) -> Path:
    dest = tmp_root / case_name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(fixture_root, dest, ignore=shutil.ignore_patterns(*FIXTURE_IGNORE_PATTERNS))
    return dest


def _check_py_comment(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c01_py_comment")
    target = case / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "api.py"
    target.write_text("# planted comment\n" + target.read_text(encoding="utf-8"), encoding="utf-8")
    rules = {item.rule_id for item in scan_file_comments(case, target)}
    return AcceptanceCheck(
        sentence="A comment line in a Python file is rejected",
        passed="NO_PY_COMMENT" in rules,
        expected="NO_PY_COMMENT",
        actual=",".join(sorted(rules)) or "none",
    )


def _check_py_docstring(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c02_py_docstring")
    target = case / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha" / "api.py"
    target.write_text(
        '"""planted docstring"""\n' + target.read_text(encoding="utf-8"), encoding="utf-8"
    )
    rules = {item.rule_id for item in scan_file_comments(case, target)}
    return AcceptanceCheck(
        sentence="A text-only statement (docstring) in a Python file is rejected",
        passed="NO_PY_STRING_STATEMENT" in rules,
        expected="NO_PY_STRING_STATEMENT",
        actual=",".join(sorted(rules)) or "none",
    )


def _check_config_comments(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c03_config_comment")
    yaml_file = case / "config" / "runtime_config.example.yaml"
    toml_file = case / "pyproject.toml"
    env_file = case / "config" / "secrets.example.env"
    yaml_file.write_text('# yaml note\nschema_version: "2.0"\n', encoding="utf-8")
    toml_file.write_text("# toml note\n" + toml_file.read_text(encoding="utf-8"), encoding="utf-8")
    env_file.write_text("# env note\nRAG_FORGE_LLM_API_KEY=\n", encoding="utf-8")
    hits = [
        any(item.rule_id == "NO_CONFIG_COMMENT" for item in scan_file_comments(case, path))
        for path in (yaml_file, toml_file, env_file)
    ]
    return AcceptanceCheck(
        sentence="A comment in a settings file (YAML, TOML or .env) is rejected",
        passed=all(hits),
        expected="yaml=True,toml=True,env=True",
        actual=f"yaml={hits[0]},toml={hits[1]},env={hits[2]}",
    )


def _check_script_comments(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c04_script_comment")
    bat_file = case / "run.bat"
    sh_file = case / "run.sh"
    bat_file.write_text("@echo off\r\nREM planted batch comment\r\nexit /b 0\r\n", encoding="utf-8")
    sh_file.write_text("#!/usr/bin/env bash\n# planted shell comment\necho ok\n", encoding="utf-8")
    bat_hit = any(
        item.rule_id == "NO_SCRIPT_COMMENT" for item in scan_file_comments(case, bat_file)
    )
    sh_hit = any(item.rule_id == "NO_SCRIPT_COMMENT" for item in scan_file_comments(case, sh_file))
    return AcceptanceCheck(
        sentence="A comment in a launcher script (.bat or .sh) is rejected",
        passed=bat_hit and sh_hit,
        expected="bat=True,sh=True",
        actual=f"bat={bat_hit},sh={sh_hit}",
    )


def _check_shell_non_comment_hash(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c05_shell_hash")
    sh_file = case / "run.sh"
    sh_file.write_text(
        '#!/usr/bin/env bash\nCOUNT="${#0}"\nARGS=$#\nTRIM="${COUNT#0}"\n'
        'printf "%s %s %s\\n" "$COUNT" "$ARGS" "$TRIM"\n',
        encoding="utf-8",
    )
    violations = scan_file_comments(case, sh_file)
    return AcceptanceCheck(
        sentence="A '#' sign used inside a shell command, not as a comment, is accepted",
        passed=not violations,
        expected="0 violations",
        actual=f"{len(violations)} violations",
    )


def _check_web_asset_comments(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c06_web_comments")
    pkg_dir = case / "modules" / "M01_sample_alpha" / "src" / "m01_sample_alpha"
    html_file = pkg_dir / "page.html"
    css_file = pkg_dir / "style.css"
    js_file = pkg_dir / "app.js"
    html_file.write_text("<!-- planted --><div>ok</div>\n", encoding="utf-8")
    css_file.write_text("/* planted */\nbody { color: black; }\n", encoding="utf-8")
    js_file.write_text("// planted\nconst item = 1;\n", encoding="utf-8")
    hits = [
        any(item.rule_id == "NO_WEB_ASSET_COMMENT" for item in scan_file_comments(case, path))
        for path in (html_file, css_file, js_file)
    ]
    return AcceptanceCheck(
        sentence="A comment in a web page, style sheet or script file is rejected",
        passed=all(hits),
        expected="html=True,css=True,js=True",
        actual=f"html={hits[0]},css={hits[1]},js={hits[2]}",
    )


def run_comment_checks(fixture_root: Path, tmp_root: Path) -> list[AcceptanceCheck]:
    return [
        _check_py_comment(fixture_root, tmp_root),
        _check_py_docstring(fixture_root, tmp_root),
        _check_config_comments(fixture_root, tmp_root),
        _check_script_comments(fixture_root, tmp_root),
        _check_shell_non_comment_hash(fixture_root, tmp_root),
        _check_web_asset_comments(fixture_root, tmp_root),
    ]
