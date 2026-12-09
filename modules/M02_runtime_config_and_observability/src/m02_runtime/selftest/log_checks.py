import json
import subprocess
import sys
from pathlib import Path

from m02_runtime.contracts import RuntimeOpenRequest
from m02_runtime.selftest.report import SelfTestCheck
from m02_runtime.session import open_runtime

TWO_PROGRAMS_SENTENCE: str = "Two programs logging at the same time wrote 2 separate log files"
PROBE_EVENT: str = "probe_tick"
PROBE_EVENTS: int = 40
PROBE_PAUSE_SECONDS: float = 0.02
PROBE_TIMEOUT_SECONDS: float = 180.0


def run_log_probe(app_root: Path, events: int) -> int:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest")
    with open_runtime(request) as context:
        for index in range(events):
            context.logger.event("M02", "INFO", PROBE_EVENT, {"index": index})
            context.clock.sleep(PROBE_PAUSE_SECONDS)
    return 0


def _probe_command(case_root: Path) -> list[str]:
    return [
        sys.executable,
        "-m",
        "m02_runtime.api",
        "log-probe",
        "--root",
        str(case_root),
        "--events",
        str(PROBE_EVENTS),
    ]


def _count_probe_lines(log_file: Path) -> int:
    lines = log_file.read_text(encoding="utf-8").splitlines()
    return sum(1 for line in lines if json.loads(line).get("event") == PROBE_EVENT)


def check_two_programs_log_separately(work_dir: Path) -> SelfTestCheck:
    case_root = work_dir / "two_programs"
    (case_root / "config").mkdir(parents=True, exist_ok=True)
    programs = [subprocess.Popen(_probe_command(case_root)) for _ in range(2)]
    exit_codes = [program.wait(timeout=PROBE_TIMEOUT_SECONDS) for program in programs]
    log_files = sorted((case_root / "app-runtime-logs").rglob("*.jsonl"))
    line_counts = [_count_probe_lines(log_file) for log_file in log_files]
    passed = (
        exit_codes == [0, 0]
        and len(log_files) == len(programs)
        and line_counts == [PROBE_EVENTS] * len(programs)
    )
    return SelfTestCheck(
        sentence=TWO_PROGRAMS_SENTENCE,
        passed=passed,
        expected=f"2 files with {PROBE_EVENTS} events each, exit codes [0, 0]",
        actual=f"{len(log_files)} files with events {line_counts}, exit codes {exit_codes}",
    )
