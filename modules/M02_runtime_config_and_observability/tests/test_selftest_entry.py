import json
from pathlib import Path

import pytest

from m02_runtime.api import main

JUDGE_KEY = "sk-TEST-DUMMY-123"
JUDGE_OWN_CHECKS = 2


def _judge_like_root(tmp_path: Path) -> Path:
    root = tmp_path / "judge-root"
    (root / "config").mkdir(parents=True)
    (root / "config" / "runtime_config.yaml").write_text(
        'schema_version: "2.0"\nllm:\n  timeout_seconds: 120\n', encoding="utf-8"
    )
    (root / "config" / "secrets.env").write_text(
        f"RAG_FORGE_LLM_API_KEY={JUDGE_KEY}\n", encoding="utf-8"
    )
    for folder in (".staging", ".runtime", "knowledge-bases", "app-runtime-logs"):
        (root / folder).mkdir()
    return root


def _run_main(monkeypatch: pytest.MonkeyPatch, arguments: list[str]) -> int:
    monkeypatch.setattr("sys.argv", ["rag-forge-m02", *arguments])
    with pytest.raises(SystemExit) as finished:
        main()
    return int(str(finished.value.code))


def test_self_test_reports_every_golden_check_passing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _judge_like_root(tmp_path)
    report = tmp_path / "report.json"
    arguments = ["self-test", "--root", str(root), "--cache-root", str(tmp_path / "cache")]
    exit_code = _run_main(monkeypatch, [*arguments, "--report", str(report)])
    items = json.loads(report.read_text(encoding="utf-8"))
    golden_file = Path(__file__).parent / "acceptance.golden.txt"
    golden = golden_file.read_text(encoding="utf-8").splitlines()
    expected_sentences = [line.removeprefix("[PASS] ") for line in golden[:-JUDGE_OWN_CHECKS]]
    assert [item["sentence"] for item in items] == expected_sentences
    assert [item["actual"] for item in items if not item["passed"]] == []
    assert exit_code == 0


def test_self_test_log_has_module_entries_and_no_test_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _judge_like_root(tmp_path)
    report = tmp_path / "report.json"
    _run_main(monkeypatch, ["self-test", "--root", str(root), "--report", str(report)])
    log_texts = [item.read_text(encoding="utf-8") for item in root.rglob("*.jsonl")]
    main_logs = list((root / "app-runtime-logs").rglob("*.jsonl"))
    assert len(main_logs) == 1
    assert '"M02"' in main_logs[0].read_text(encoding="utf-8")
    assert '"redaction_probe"' in main_logs[0].read_text(encoding="utf-8")
    assert all("sk-TEST" not in text for text in log_texts)


def test_log_probe_writes_one_file_per_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "probe"
    root.mkdir()
    for _ in range(2):
        assert _run_main(monkeypatch, ["log-probe", "--root", str(root), "--events", "3"]) == 0
    log_files = list((root / "app-runtime-logs").rglob("*.jsonl"))
    assert len(log_files) == 2
