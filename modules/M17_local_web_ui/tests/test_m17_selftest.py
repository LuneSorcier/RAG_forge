import json
from pathlib import Path

from m17_web_ui.selftest.harness import run_selftest_from_args


def test_m17_selftest_passes_and_matches_golden(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    test_key = "sk-TEST-DUMMY-123"
    (config_dir / "secrets.env").write_text(f"RAG_FORGE_LLM_API_KEY={test_key}\n", encoding="utf-8")
    report_path = tmp_path / "report.json"
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"

    exit_code = run_selftest_from_args(
        ["--root", str(tmp_path), "--cache-root", str(cache_root), "--report", str(report_path)]
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert [item for item in report if not item["passed"]] == []
    assert exit_code == 0
    assert len(report) == 9

    golden_path = Path(__file__).resolve().parent / "acceptance.golden.txt"
    golden_lines = [
        line.removeprefix("[PASS] ")
        for line in golden_path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    assert [item["sentence"] for item in report] == golden_lines[:9]

    log_files = list((tmp_path / "app-runtime-logs").rglob("*.jsonl"))
    assert log_files
    combined_logs = "\n".join(file.read_text(encoding="utf-8") for file in log_files)
    assert '"M17"' in combined_logs
    assert test_key not in combined_logs
