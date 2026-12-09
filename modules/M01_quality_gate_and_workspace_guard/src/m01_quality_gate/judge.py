import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from pydantic import ValidationError

from m01_quality_gate.contracts import AcceptanceCheck, AcceptanceReport, AcceptRequest
from m01_quality_gate.discovery import (
    list_module_dirs,
    module_number_from_name,
    normalize_lf_bytes,
    resolve_module_dir,
)
from m01_quality_gate.runner import run_pytest_for_module, run_selftest_watched

GOLDEN_HASH_PATTERN: re.Pattern[str] = re.compile(r"^Golden SHA-256:\s*([0-9a-f]{64})\s*$", re.M)
TEST_DUMMY_KEY: str = "sk-TEST-DUMMY-123"
STAGING_WATCHED_MODULES: frozenset[str] = frozenset({"M11", "M15", "M17"})
OK_LINE_PREFIX: str = "[PASS] "
J1_SENTENCE: str = "All automated tests of this module passed"
J2_SENTENCE: str = "The run log has entries from this module and does not contain the test key"
J3_SENTENCE: str = "The judge's own folder watcher saw at most 1 raw file, and 0 at the end"


def _read_ticket_golden_hash(repo_root: Path, module_num: str) -> str | None:
    issues_dir = repo_root / ".scratch" / "rag-forge" / "issues"
    if not issues_dir.is_dir():
        return None
    matches = sorted(issues_dir.glob(f"{module_num}-*.md"))
    if not matches:
        return None
    text = matches[0].read_text(encoding="utf-8")
    found = GOLDEN_HASH_PATTERN.search(text)
    return found.group(1) if found is not None else None


def _prepare_temp_root(repo_root: Path, tmp_root: Path) -> None:
    tmp_config = tmp_root / "config"
    tmp_config.mkdir(parents=True, exist_ok=True)
    src_config = repo_root / "config"
    if src_config.is_dir():
        for example in src_config.glob("*.example.yaml"):
            target_name = example.name.replace(".example.yaml", ".yaml")
            shutil.copy2(example, tmp_config / target_name)
        selectors = src_config / "selectors.yaml"
        if selectors.is_file():
            shutil.copy2(selectors, tmp_config / "selectors.yaml")
    (tmp_config / "secrets.env").write_text(
        f"RAG_FORGE_LLM_API_KEY={TEST_DUMMY_KEY}\n",
        encoding="utf-8",
    )
    for folder in (".staging", ".runtime", "knowledge-bases", "app-runtime-logs"):
        (tmp_root / folder).mkdir(parents=True, exist_ok=True)


def _check_runtime_logs(tmp_root: Path, module_id: str) -> tuple[bool, str, str]:
    logs_dir = tmp_root / "app-runtime-logs"
    log_files = sorted(logs_dir.rglob("*.jsonl")) if logs_dir.is_dir() else []
    has_module_entry = False
    leaked_key = False
    for log_file in log_files:
        text = log_file.read_text(encoding="utf-8")
        if TEST_DUMMY_KEY in text:
            leaked_key = True
        if f'"{module_id}"' in text:
            has_module_entry = True
    passed = has_module_entry and not leaked_key
    actual = f"entries={has_module_entry}, leaked_key={leaked_key}"
    return (passed, "entries=True, leaked_key=False", actual)


def _copy_runtime_logs_back(repo_root: Path, tmp_root: Path) -> Path | None:
    tmp_logs = tmp_root / "app-runtime-logs"
    if not tmp_logs.is_dir():
        return None
    copied_path: Path | None = None
    for log_file in sorted(tmp_logs.rglob("*.jsonl")):
        rel = log_file.relative_to(tmp_logs)
        dest = repo_root / "app-runtime-logs" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(log_file, dest)
        copied_path = dest
    return copied_path


def _load_selftest_checks(report_path: Path) -> list[AcceptanceCheck]:
    if not report_path.is_file():
        return []
    try:
        raw_items = json.loads(report_path.read_text(encoding="utf-8"))
        if not isinstance(raw_items, list):
            return []
        checks = [AcceptanceCheck.model_validate(item) for item in raw_items]
    except (json.JSONDecodeError, ValidationError):
        return []
    return checks


def _append_judge_checks(
    checks: list[AcceptanceCheck],
    module_id: str,
    tmp_root: Path,
    staging_counts: tuple[int, int],
    *,
    pytest_ok: bool,
) -> None:
    checks.append(
        AcceptanceCheck(
            sentence=J1_SENTENCE,
            passed=pytest_ok,
            expected="pytest exit 0",
            actual="pytest exit 0" if pytest_ok else "pytest failed",
        )
    )
    if module_id != "M01":
        log_ok, expected_log, actual_log = _check_runtime_logs(tmp_root, module_id)
        checks.append(
            AcceptanceCheck(
                sentence=J2_SENTENCE,
                passed=log_ok,
                expected=expected_log,
                actual=actual_log,
            )
        )
    if module_id in STAGING_WATCHED_MODULES:
        peak_files, end_files = staging_counts
        checks.append(
            AcceptanceCheck(
                sentence=J3_SENTENCE,
                passed=peak_files <= 1 and end_files == 0,
                expected="peak<=1, end=0",
                actual=f"peak={peak_files}, end={end_files}",
            )
        )


def _verify_golden_alignment(
    checks: list[AcceptanceCheck],
    golden_lines: list[str],
) -> bool:
    aligned = len(checks) == len(golden_lines)
    for index, check in enumerate(checks):
        status_tag = "[PASS]" if check.passed else "[FAIL]"
        if check.passed:
            sys.stdout.write(f"{status_tag} {check.sentence}\n")
        else:
            sys.stdout.write(
                f"{status_tag} {check.sentence} — expected {check.expected}, got {check.actual}\n"
            )
        golden_line = golden_lines[index] if index < len(golden_lines) else ""
        expected_sentence = golden_line.removeprefix(OK_LINE_PREFIX)
        if check.sentence != expected_sentence:
            aligned = False
            sys.stdout.write(
                "[FAIL] The printed checks differ from the golden list — "
                f'expected "{golden_line}", got "{status_tag} {check.sentence}"\n'
            )
    for missing_line in golden_lines[len(checks) :]:
        sys.stdout.write(
            "[FAIL] The printed checks differ from the golden list — "
            f'expected "{missing_line}", got "<missing>"\n'
        )
    return aligned


def _refuse_tampered_golden(
    module_id: str,
    expected_sha: str | None,
    actual_sha: str,
) -> AcceptanceReport:
    msg = (
        "The list of checks was changed after the ticket was written — "
        f"expected {expected_sha}, got {actual_sha}"
    )
    sys.stdout.write(f"[FAIL] {msg}\n")
    sys.stdout.write(f"{module_id} ACCEPTANCE: FAIL (0/1 checks)\n")
    check = AcceptanceCheck(
        sentence=msg,
        passed=False,
        expected=expected_sha,
        actual=actual_sha,
    )
    return AcceptanceReport(module_id=module_id, passed=False, checks=(check,))


def _execute_judged_run(
    repo_root: Path,
    module_dir: Path,
    module_id: str,
    num_str: str,
    golden_lines: list[str],
) -> tuple[list[AcceptanceCheck], bool]:
    with tempfile.TemporaryDirectory(prefix=f"rag-forge-accept-{num_str}-") as tmp_name:
        tmp_root = Path(tmp_name)
        _prepare_temp_root(repo_root, tmp_root)
        report_path = tmp_root / "report.json"
        _, _, peak_files, end_files = run_selftest_watched(
            repo_root, f"rag-forge-m{num_str}", tmp_root, report_path
        )
        pytest_ok, _ = run_pytest_for_module(repo_root, module_dir)
        checks = _load_selftest_checks(report_path)
        _append_judge_checks(
            checks,
            module_id,
            tmp_root,
            (peak_files, end_files),
            pytest_ok=pytest_ok,
        )
        aligned = _verify_golden_alignment(checks, golden_lines)
        if module_id != "M01":
            copied = _copy_runtime_logs_back(repo_root, tmp_root)
            if copied is not None:
                sys.stdout.write(f"RUNTIME LOG: {copied}\n")
    return (checks, aligned)


def _judge_single_module(repo_root: Path, module_dir: Path) -> AcceptanceReport:
    num = module_number_from_name(module_dir.name)
    module_id = f"M{num:02d}" if num is not None else module_dir.name
    num_str = f"{num:02d}" if num is not None else "00"
    golden_file = module_dir / "tests" / "acceptance.golden.txt"
    expected_sha = _read_ticket_golden_hash(repo_root, num_str)
    actual_bytes = normalize_lf_bytes(golden_file.read_bytes()) if golden_file.is_file() else b""
    actual_sha = hashlib.sha256(actual_bytes).hexdigest()
    if expected_sha is None or actual_sha != expected_sha:
        return _refuse_tampered_golden(module_id, expected_sha, actual_sha)
    golden_lines = [line for line in actual_bytes.decode("utf-8").splitlines() if line]
    checks, aligned = _execute_judged_run(repo_root, module_dir, module_id, num_str, golden_lines)
    passed_count = sum(1 for item in checks if item.passed)
    all_passed = aligned and passed_count == len(golden_lines)
    verdict = "PASS" if all_passed else "FAIL"
    sys.stdout.write(
        f"{module_id} ACCEPTANCE: {verdict} ({passed_count}/{len(golden_lines)} checks)\n"
    )
    return AcceptanceReport(module_id=module_id, passed=all_passed, checks=tuple(checks))


def accept_target_modules(request: AcceptRequest) -> tuple[AcceptanceReport, ...]:
    if request.module_ids:
        dirs = [
            resolve_module_dir(request.repo_root, module_id, require_pyproject=True)
            for module_id in request.module_ids
        ]
    else:
        dirs = list(list_module_dirs(request.repo_root))
    return tuple(_judge_single_module(request.repo_root, mod_dir) for mod_dir in dirs)
