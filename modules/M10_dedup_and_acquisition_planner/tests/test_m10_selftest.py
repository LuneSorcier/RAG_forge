import json
from pathlib import Path

from m10_acquisition_planner.cli import run_cli


def test_self_test_reports_nine_passing_checks(tmp_path: Path) -> None:
    report = tmp_path / "report.json"
    code = run_cli(["self-test", "--root", str(tmp_path), "--report", str(report)])
    checks = json.loads(report.read_text(encoding="utf-8"))
    assert code == 0
    assert len(checks) == 9
    assert all(item["passed"] for item in checks)
    logs = list((tmp_path / "app-runtime-logs").rglob("*.jsonl"))
    assert logs
    assert '"M10"' in logs[0].read_text(encoding="utf-8")
