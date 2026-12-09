import hashlib
from pathlib import Path

import pytest

from m01_quality_gate.api import (
    accept_modules,
    compute_module_tree_hash,
    create_clean_copy,
    create_new_module,
    dispatch_launch,
)
from m01_quality_gate.contracts import AcceptRequest, NewModuleRequest


def test_create_new_module_scaffolds_deliverable_layout_and_matching_log(tmp_path: Path) -> None:
    created = create_new_module(
        NewModuleRequest(repo_root=tmp_path, module_id="M05", slug="semantic_query_planner")
    )
    assert created == tmp_path / "modules" / "M05_semantic_query_planner"
    assert (created / "pyproject.toml").is_file()
    assert (created / "src" / "m05_query_planner" / "__init__.py").read_text(encoding="utf-8") == ""
    assert (created / "src" / "m05_query_planner" / "py.typed").is_file()
    assert (created / "src" / "m05_query_planner" / "contracts.py").is_file()
    assert (created / "src" / "m05_query_planner" / "api.py").is_file()
    assert (created / "tests" / "acceptance.golden.txt").is_file()
    logs = list((created / "agent-logs").glob("05-*.md"))
    assert len(logs) == 1
    log_text = logs[0].read_text(encoding="utf-8")
    assert "Acceptance Result" in log_text
    assert "pending" in log_text
    assert compute_module_tree_hash(tmp_path, "M05") in log_text


def test_create_clean_copy_excludes_secrets_extended_caches_and_packs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = tmp_path / "src_repo"
    dest = tmp_path / "clean_dest"
    (source / "config").mkdir(parents=True)
    (source / ".runtime" / "cache").mkdir(parents=True)
    (source / "knowledge-bases" / "demo-topic").mkdir(parents=True)
    (source / "app-runtime-logs" / "2026-12-09").mkdir(parents=True)
    (source / ".gitignore").write_text(
        "config/*.yaml\n!config/*.example.yaml\nconfig/secrets.env\n"
        ".runtime/\n.staging/\nknowledge-bases/\napp-runtime-logs/\n",
        encoding="utf-8",
    )
    (source / "GLOSSARY.md").write_text("# Glossary\n", encoding="utf-8")
    (source / "config" / "runtime_config.example.yaml").write_text(
        'schema_version: "2.0"\n', encoding="utf-8"
    )
    (source / "config" / "secrets.env").write_text("RAG_FORGE_LLM_API_KEY=sk-12345678\n")
    (source / "config" / "extended_sources_config.yaml").write_text("enabled: true\n")
    (source / ".runtime" / "cache" / "cached.bin").write_bytes(b"123")
    (source / "knowledge-bases" / "demo-topic" / "index.sqlite").write_bytes(b"db")
    (source / "app-runtime-logs" / "2026-12-09" / "run.jsonl").write_text("{}\n")

    copied_count = create_clean_copy(source, dest)
    captured = capsys.readouterr().out
    assert copied_count >= 2
    assert "Knowledge Packs are not copied." in captured
    assert (dest / "GLOSSARY.md").is_file()
    assert (dest / "config" / "runtime_config.example.yaml").is_file()
    assert not (dest / "config" / "secrets.env").exists()
    assert not (dest / "config" / "extended_sources_config.yaml").exists()
    assert not (dest / ".runtime" / "cache" / "cached.bin").exists()
    assert not (dest / "knowledge-bases" / "demo-topic").exists()
    assert not (dest / "app-runtime-logs" / "2026-12-09" / "run.jsonl").exists()
    assert (dest / "knowledge-bases").is_dir()
    assert (dest / ".staging").is_dir()


def test_dispatch_launch_refuses_unbuilt_module(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / ".runtime").mkdir(parents=True)
    exit_code = dispatch_launch(tmp_path, ("m17", "self-test"))
    captured = capsys.readouterr().out
    assert exit_code == 1
    assert "Not available yet: module M17 is not built" in captured


def test_accept_modules_refuses_tampered_golden_list(tmp_path: Path) -> None:
    created = create_new_module(
        NewModuleRequest(
            repo_root=tmp_path,
            module_id="M02",
            slug="runtime_config_and_observability",
        )
    )
    ticket_dir = tmp_path / ".scratch" / "rag-forge" / "issues"
    ticket_dir.mkdir(parents=True)
    expected_bytes = b"[PASS] Original check\n"
    expected_sha = hashlib.sha256(expected_bytes).hexdigest()
    (ticket_dir / "02-runtime-demo.md").write_text(
        f"# 02: M02 Demo\n\nGolden SHA-256: {expected_sha}\n",
        encoding="utf-8",
    )
    (created / "tests" / "acceptance.golden.txt").write_text(
        "[PASS] Tampered check\n",
        encoding="utf-8",
    )
    reports = accept_modules(AcceptRequest(repo_root=tmp_path, module_ids=("M02",)))
    assert len(reports) == 1
    assert reports[0].passed is False
    assert (
        "The list of checks was changed after the ticket was written"
        in reports[0].checks[0].sentence
    )
