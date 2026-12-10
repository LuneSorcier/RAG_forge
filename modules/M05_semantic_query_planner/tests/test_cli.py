import json
from pathlib import Path

from m05_query_planner.cli import run_cli


def test_cli_selftest_writes_passing_report(tmp_path: Path) -> None:
    report_path = tmp_path / "report.json"
    exit_code = run_cli(["self-test", "--root", str(tmp_path), "--report", str(report_path)])
    assert exit_code == 0
    checks = json.loads(report_path.read_text(encoding="utf-8"))
    assert len(checks) == 8
    assert all(item["passed"] is True for item in checks)
