import json
from pathlib import Path

from m16_cli import api


def test_m16_selftest_passes_and_matches_golden(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    test_key = "sk-TEST-DUMMY-123"
    (config_dir / "secrets.env").write_text(f"RAG_FORGE_LLM_API_KEY={test_key}\n", encoding="utf-8")
    report_path = tmp_path / "report.json"
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"

    exit_code = api.run_cli(
        [
            "self-test",
            "--root",
            str(tmp_path),
            "--cache-root",
            str(cache_root),
            "--report",
            str(report_path),
        ]
    )
    assert exit_code == 0
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert len(report) == 8
    assert all(item["passed"] for item in report)

    golden_path = Path(__file__).resolve().parent / "acceptance.golden.txt"
    golden_lines = [
        line.removeprefix("[PASS] ")
        for line in golden_path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    assert [item["sentence"] for item in report] == golden_lines[:8]

    log_files = list((tmp_path / "app-runtime-logs").rglob("*.jsonl"))
    assert log_files
    combined_logs = "\n".join(file.read_text(encoding="utf-8") for file in log_files)
    assert '"M16"' in combined_logs
    assert test_key not in combined_logs
