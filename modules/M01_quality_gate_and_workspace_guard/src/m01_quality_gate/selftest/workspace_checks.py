import contextlib
import io
from collections.abc import Callable
from pathlib import Path

from m01_quality_gate.contracts import AcceptanceCheck, AcceptRequest, GateReport, GateRequest
from m01_quality_gate.judge import accept_target_modules
from m01_quality_gate.launch import dispatch_verb, ensure_platform_venv, platform_fingerprint
from m01_quality_gate.selftest.comment_checks import clone_clean_repo
from m01_quality_gate.workspace_ops import run_clean_copy

type GateRunner = Callable[[GateRequest], GateReport]


def _check_tampered_golden_refused(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c17_tampered_golden")
    golden = case / "modules" / "M01_sample_alpha" / "tests" / "acceptance.golden.txt"
    golden.write_text("[PASS] Tampered check line\n", encoding="utf-8")
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        reports = accept_target_modules(AcceptRequest(repo_root=case, module_ids=("M01",)))
    refused = (
        len(reports) == 1
        and not reports[0].passed
        and len(reports[0].checks) == 1
        and "The list of checks was changed after the ticket was written"
        in reports[0].checks[0].sentence
    )
    return AcceptanceCheck(
        sentence="A changed list of checks is refused before any check runs",
        passed=refused,
        expected="refused before running",
        actual="refused" if refused else buffer.getvalue().strip(),
    )


def _check_clean_copy_isolation(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c18_clean_copy_src")
    dest = tmp_root / "c18_clean_copy_dest"
    (case / "config" / "secrets.env").write_text(
        "RAG_FORGE_LLM_API_KEY=sk-TEST-123456\n", encoding="utf-8"
    )
    (case / "config" / "extended_sources_config.yaml").write_text(
        "enabled: true\n", encoding="utf-8"
    )
    (case / ".runtime" / "cache").mkdir(parents=True, exist_ok=True)
    (case / ".runtime" / "cache" / "item.bin").write_bytes(b"cache")
    (case / "knowledge-bases" / "pack-a").mkdir(parents=True, exist_ok=True)
    (case / "knowledge-bases" / "pack-a" / "index.sqlite").write_bytes(b"pack")
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        run_clean_copy(case, dest)
    excluded_ok = (
        not (dest / "config" / "secrets.env").exists()
        and not (dest / "config" / "extended_sources_config.yaml").exists()
        and not (dest / ".runtime" / "cache" / "item.bin").exists()
        and not (dest / "knowledge-bases" / "pack-a").exists()
        and (dest / "pyproject.toml").is_file()
        and "Knowledge Packs are not copied." in buffer.getvalue()
    )
    return AcceptanceCheck(
        sentence=(
            "A clean copy of the app contains no secrets file, no extended-source settings, "
            "no caches and no packs"
        ),
        passed=excluded_ok,
        expected="all private/runtime artifacts excluded",
        actual="clean" if excluded_ok else "unexpected files present",
    )


def _check_moved_or_os_triggers_reprovision(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c19_moved_env")
    stale_marker = case / ".runtime" / "venv" / "stale.txt"
    stale_marker.parent.mkdir(parents=True, exist_ok=True)
    stale_marker.write_text("old\n", encoding="utf-8")
    platform_file = case / ".runtime" / "platform.txt"
    platform_file.write_text("os=win32\narch=AMD64\npath=/previous/location\n", encoding="utf-8")
    sync_calls: list[Path] = []

    def _fake_sync(root: Path) -> int:
        sync_calls.append(root)
        (root / ".runtime" / "venv").mkdir(parents=True, exist_ok=True)
        return 0

    rebuilt_moved = ensure_platform_venv(case, sync_runner=_fake_sync)
    stale_removed = not stale_marker.exists()
    platform_file.write_text(f"os=other_os\narch=arm64\npath={case.resolve()}\n", encoding="utf-8")
    rebuilt_os = ensure_platform_venv(case, sync_runner=_fake_sync)
    rebuilt_same = ensure_platform_venv(case, sync_runner=_fake_sync)
    passed = (
        rebuilt_moved and stale_removed and rebuilt_os and not rebuilt_same and len(sync_calls) == 2
    )
    return AcceptanceCheck(
        sentence=(
            "Moving the app to another folder or computer type triggers a fresh setup "
            "of its Python environment"
        ),
        passed=passed,
        expected="moved=True,os=True,same=False,calls=2",
        actual=f"moved={rebuilt_moved},os={rebuilt_os},same={rebuilt_same},calls={len(sync_calls)}",
    )


def _check_unbuilt_module_message(fixture_root: Path, tmp_root: Path) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c20_unbuilt_module")
    platform_file = case / ".runtime" / "platform.txt"
    platform_file.parent.mkdir(parents=True, exist_ok=True)
    platform_file.write_text(platform_fingerprint(case), encoding="utf-8")
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        exit_code = dispatch_verb(case, ("m17", "self-test"))
    output = buffer.getvalue().strip()
    expected_msg = "Not available yet: module M17 is not built"
    return AcceptanceCheck(
        sentence=(
            "Asking for a module that is not built yet prints "
            '"Not available yet: module M17 is not built"'
        ),
        passed=exit_code != 0 and expected_msg in output,
        expected=expected_msg,
        actual=output or f"exit={exit_code}",
    )


def _check_clean_sample_repo(
    fixture_root: Path,
    tmp_root: Path,
    gate_runner: GateRunner,
) -> AcceptanceCheck:
    case = clone_clean_repo(fixture_root, tmp_root, "c21_clean_repo")
    report = gate_runner(GateRequest(repo_root=case, module_ids=()))
    detail = "; ".join(f"{item.rule_id}:{item.file_path}" for item in report.violations[:3])
    return AcceptanceCheck(
        sentence="A clean sample app folder has 0 rule violations",
        passed=report.passed and not report.violations,
        expected="0 violations",
        actual="0 violations" if not report.violations else f"{len(report.violations)} ({detail})",
    )


def run_workspace_checks(
    fixture_root: Path,
    tmp_root: Path,
    gate_runner: GateRunner,
) -> list[AcceptanceCheck]:
    return [
        _check_tampered_golden_refused(fixture_root, tmp_root),
        _check_clean_copy_isolation(fixture_root, tmp_root),
        _check_moved_or_os_triggers_reprovision(fixture_root, tmp_root),
        _check_unbuilt_module_message(fixture_root, tmp_root),
        _check_clean_sample_repo(fixture_root, tmp_root, gate_runner),
    ]
