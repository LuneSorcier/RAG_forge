import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from m01_quality_gate.agent_log_rules import check_agent_logs
from m01_quality_gate.comment_rules import scan_file_comments
from m01_quality_gate.contracts import (
    AcceptanceReport,
    AcceptRequest,
    GateReport,
    GateRequest,
    GateViolation,
    NewModuleRequest,
)
from m01_quality_gate.discovery import (
    ModuleResolutionError,
    compute_tree_hash,
    iter_tracked_files,
    resolve_module_dir,
)
from m01_quality_gate.import_rules import check_import_contracts
from m01_quality_gate.judge import accept_target_modules
from m01_quality_gate.launch import dispatch_verb
from m01_quality_gate.layout_rules import check_module_layout, check_readability_limits
from m01_quality_gate.runner import (
    run_lock_check,
    run_mypy_check,
    run_pytest_check,
    run_ruff_check,
    run_ruff_format_check,
)
from m01_quality_gate.selftest.harness import run_m01_selftest
from m01_quality_gate.state_rules import check_shared_mutable_state
from m01_quality_gate.workspace_ops import (
    WorkspaceCommandError,
    emit_runtime_log,
    run_clean_copy,
    scaffold_new_module,
)


def _resolve_target_dirs(repo_root: Path, module_ids: tuple[str, ...]) -> tuple[Path, ...]:
    if not module_ids:
        return ()
    return tuple(resolve_module_dir(repo_root, module_id) for module_id in module_ids)


def check_gate(request: GateRequest) -> GateReport:
    tracked = iter_tracked_files(request.repo_root)
    target_dirs = _resolve_target_dirs(request.repo_root, request.module_ids)
    violations: list[GateViolation] = []
    for file_path in tracked:
        if target_dirs and not any(file_path.is_relative_to(mod_dir) for mod_dir in target_dirs):
            continue
        violations.extend(scan_file_comments(request.repo_root, file_path))
    violations.extend(
        check_module_layout(
            request.repo_root,
            tracked,
            target_dirs,
            check_root=not request.module_ids,
        )
    )
    violations.extend(check_import_contracts(request.repo_root, tracked, target_dirs))
    violations.extend(check_shared_mutable_state(request.repo_root, tracked, target_dirs))
    violations.extend(check_readability_limits(request.repo_root, tracked, target_dirs))
    violations.extend(check_agent_logs(request.repo_root, target_dirs))
    violations.extend(run_ruff_check(request.repo_root, target_dirs))
    violations.extend(run_ruff_format_check(request.repo_root, target_dirs))
    violations.extend(run_mypy_check(request.repo_root, target_dirs))
    violations.extend(run_pytest_check(request.repo_root, target_dirs))
    violations.extend(run_lock_check(request.repo_root))
    return GateReport(
        passed=not violations,
        scanned_file_count=len(tracked),
        violations=tuple(violations),
    )


def accept_modules(request: AcceptRequest) -> tuple[AcceptanceReport, ...]:
    return accept_target_modules(request)


def compute_module_tree_hash(repo_root: Path, module_id: str) -> str:
    module_dir = resolve_module_dir(repo_root, module_id)
    return compute_tree_hash(repo_root, module_dir)


def create_new_module(request: NewModuleRequest) -> Path:
    return scaffold_new_module(request)


def create_clean_copy(repo_root: Path, destination: Path) -> int:
    return run_clean_copy(repo_root, destination)


def dispatch_launch(repo_root: Path, words: Sequence[str]) -> int:
    return dispatch_verb(repo_root, words)


def _run_check_cli(repo_root: Path, module_ids: list[str]) -> int:
    report = check_gate(GateRequest(repo_root=repo_root, module_ids=tuple(module_ids)))
    emit_runtime_log(
        repo_root,
        "cli",
        "gate_checked",
        {
            "passed": report.passed,
            "scanned_file_count": report.scanned_file_count,
            "violation_count": len(report.violations),
        },
    )
    for item in report.violations:
        sys.stdout.write(
            f"{item.rule_id} {item.file_path}:{item.line_number}:{item.column_number} "
            f"{item.detail}\n"
        )
    if report.passed:
        sys.stdout.write(f"GATE: PASS (0 problems in {report.scanned_file_count} files)\n")
        return 0
    sys.stdout.write(f"GATE: FAIL ({len(report.violations)} problems)\n")
    return 1


def _run_accept_cli(repo_root: Path, module_ids: list[str], *, run_all: bool) -> int:
    if not run_all and not module_ids:
        sys.stdout.write("Specify at least one module id (e.g. M01) or --all\n")
        return 1
    targets = () if run_all else tuple(module_ids)
    reports = accept_modules(AcceptRequest(repo_root=repo_root, module_ids=targets))
    passed = bool(reports) and all(report.passed for report in reports)
    emit_runtime_log(
        repo_root,
        "cli",
        "accept_finished",
        {"passed": passed, "modules_judged": len(reports)},
    )
    return 0 if passed else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-forge-gate")
    sub = parser.add_subparsers(dest="command", required=True)
    check_cmd = sub.add_parser("check")
    check_cmd.add_argument("module_ids", nargs="*")
    accept_cmd = sub.add_parser("accept")
    accept_cmd.add_argument("--all", action="store_true", dest="run_all")
    accept_cmd.add_argument("module_ids", nargs="*")
    hash_cmd = sub.add_parser("tree-hash")
    hash_cmd.add_argument("module_id")
    new_cmd = sub.add_parser("new-module")
    new_cmd.add_argument("module_id")
    new_cmd.add_argument("slug")
    copy_cmd = sub.add_parser("clean-copy")
    copy_cmd.add_argument("destination")
    launch_cmd = sub.add_parser("launch")
    launch_cmd.add_argument("words", nargs=argparse.REMAINDER)
    self_cmd = sub.add_parser("self-test")
    self_cmd.add_argument("--root", required=True)
    self_cmd.add_argument("--cache-root", required=True)
    self_cmd.add_argument("--report", required=True)
    return parser


def _dispatch_workspace_cli(repo_root: Path, parsed: argparse.Namespace) -> int | None:
    command = str(parsed.command)
    if command == "tree-hash":
        sys.stdout.write(f"{compute_module_tree_hash(repo_root, str(parsed.module_id))}\n")
        return 0
    if command == "new-module":
        created = create_new_module(
            NewModuleRequest(
                repo_root=repo_root,
                module_id=str(parsed.module_id),
                slug=str(parsed.slug),
            )
        )
        sys.stdout.write(f"{created}\n")
        return 0
    if command == "clean-copy":
        create_clean_copy(repo_root, Path(str(parsed.destination)))
        return 0
    return None


def _dispatch_cli(repo_root: Path, parsed: argparse.Namespace) -> int:
    command = str(parsed.command)
    if command == "check":
        return _run_check_cli(repo_root, list(parsed.module_ids))
    if command == "accept":
        return _run_accept_cli(repo_root, list(parsed.module_ids), run_all=bool(parsed.run_all))
    workspace_exit = _dispatch_workspace_cli(repo_root, parsed)
    if workspace_exit is not None:
        return workspace_exit
    if command == "launch":
        words = list(parsed.words)
        exit_code = dispatch_launch(repo_root, words)
        emit_runtime_log(
            repo_root,
            "cli",
            "launch_dispatched",
            {"verb": words[0] if words else "", "exit_code": exit_code},
        )
    else:
        exit_code = run_m01_selftest(
            repo_root=repo_root,
            tmp_root=Path(str(parsed.root)),
            report_path=Path(str(parsed.report)),
            gate_runner=check_gate,
        )
    return exit_code


def _run_cli_safely(repo_root: Path, parsed: argparse.Namespace) -> int:
    try:
        return _dispatch_cli(repo_root, parsed)
    except (ModuleResolutionError, WorkspaceCommandError) as exc:
        sys.stdout.write(f"{exc}\n")
        return 1


def main() -> None:
    repo_root = Path.cwd().resolve()
    parsed = _build_parser().parse_args(sys.argv[1:])
    raise SystemExit(_run_cli_safely(repo_root, parsed))
