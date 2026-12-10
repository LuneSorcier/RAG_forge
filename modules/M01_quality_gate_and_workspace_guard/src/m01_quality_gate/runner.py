import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from m01_quality_gate.contracts import GateRuleId, GateViolation
from m01_quality_gate.discovery import find_module_package_dir, list_module_dirs

STAGING_POLL_INTERVAL_SECONDS: float = 0.05
SELFTEST_TIMEOUT_SECONDS: int = 1800
WATCHER_JOIN_TIMEOUT_SECONDS: float = 2.0
MAX_DETAIL_LENGTH: int = 200
VENV_ROOT_PARENT_DEPTH: int = 2


def _tool_executable(tool_name: str) -> str:
    scripts_dir = Path(sys.executable).parent
    for suffix in (".exe", ""):
        candidate = scripts_dir / f"{tool_name}{suffix}"
        if candidate.is_file():
            return str(candidate)
    resolved = shutil.which(tool_name)
    return resolved if resolved is not None else tool_name


def _active_runtime_dir() -> Path | None:
    parents = Path(sys.executable).resolve().parents
    if len(parents) > VENV_ROOT_PARENT_DEPTH:
        return parents[VENV_ROOT_PARENT_DEPTH]
    return None


def _uv_executable(repo_root: Path) -> str:
    for suffix in (".exe", ""):
        local_uv = repo_root / ".runtime" / "uv" / f"uv{suffix}"
        if local_uv.is_file():
            return str(local_uv)
    active_runtime = _active_runtime_dir()
    if active_runtime is not None:
        uv_name = "uv.exe" if os.name == "nt" else "uv"
        active_uv = active_runtime / "uv" / uv_name
        if active_uv.is_file():
            return str(active_uv)
    resolved = shutil.which("uv")
    return resolved if resolved is not None else "uv"


def _build_uv_env(repo_root: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["UV_NO_CONFIG"] = "1"
    env["UV_PYTHON_PREFERENCE"] = "only-managed"
    active_runtime = _active_runtime_dir()
    local_python = repo_root / ".runtime" / "python"
    if local_python.is_dir():
        env["UV_PYTHON_INSTALL_DIR"] = str(local_python)
    elif active_runtime is not None and (active_runtime / "python").is_dir():
        env.setdefault("UV_PYTHON_INSTALL_DIR", str(active_runtime / "python"))
    local_cache = repo_root / ".runtime" / "cache" / "uv"
    if local_cache.is_dir():
        env["UV_CACHE_DIR"] = str(local_cache)
    elif active_runtime is not None and (active_runtime / "cache" / "uv").is_dir():
        env.setdefault("UV_CACHE_DIR", str(active_runtime / "cache" / "uv"))
    return env


def _build_python_env(repo_root: Path, module_dir: Path | None) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    mod_dirs = list_module_dirs(repo_root)
    src_paths = [str(mod_dir / "src") for mod_dir in mod_dirs if (mod_dir / "src").is_dir()]
    typings_dirs = [module_dir] if module_dir is not None else list(mod_dirs)
    typings_paths = [
        str(mod_dir / "typings") for mod_dir in typings_dirs if (mod_dir / "typings").is_dir()
    ]
    mypy_paths = typings_paths + src_paths
    if src_paths:
        existing_py = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = os.pathsep.join(src_paths + ([existing_py] if existing_py else []))
    if mypy_paths:
        existing_mypy = env.get("MYPYPATH", "")
        env["MYPYPATH"] = os.pathsep.join(mypy_paths + ([existing_mypy] if existing_mypy else []))
    return env


def _tool_violation(rule_id: GateRuleId, file_path: str, output: str) -> GateViolation:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    detail = lines[0][:MAX_DETAIL_LENGTH] if lines else f"{rule_id} failed"
    return GateViolation(
        rule_id=rule_id,
        file_path=file_path,
        line_number=1,
        column_number=1,
        detail=detail,
    )


def _target_paths(repo_root: Path, target_dirs: tuple[Path, ...]) -> list[str]:
    dirs = target_dirs if target_dirs else list_module_dirs(repo_root)
    return [str(mod_dir.relative_to(repo_root)) for mod_dir in dirs if mod_dir.is_dir()]


def _run_ruff(
    repo_root: Path,
    target_dirs: tuple[Path, ...],
    extra_args: tuple[str, ...],
    rule_id: GateRuleId,
) -> list[GateViolation]:
    paths = _target_paths(repo_root, target_dirs)
    if not paths or not (repo_root / "pyproject.toml").is_file():
        return []
    cfg = str(repo_root / "pyproject.toml")
    cmd = [_tool_executable("ruff"), *extra_args, "--config", cfg, *paths]
    proc = subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True, check=False)
    if proc.returncode == 0:
        return []
    return [_tool_violation(rule_id, paths[0], proc.stdout or proc.stderr)]


def run_ruff_check(repo_root: Path, target_dirs: tuple[Path, ...]) -> list[GateViolation]:
    return _run_ruff(repo_root, target_dirs, ("check",), "RUFF_ERROR")


def run_ruff_format_check(repo_root: Path, target_dirs: tuple[Path, ...]) -> list[GateViolation]:
    return _run_ruff(repo_root, target_dirs, ("format", "--check"), "FORMAT_ERROR")


def _collect_module_mypy_targets(module_dir: Path, pkg_dir: Path) -> list[str]:
    targets = [str(pkg_dir)]
    tests_dir = module_dir / "tests"
    if tests_dir.is_dir():
        test_files = [
            str(item)
            for item in sorted(tests_dir.rglob("*.py"))
            if "fixtures" not in item.relative_to(tests_dir).parts
        ]
        targets.extend(test_files)
    return targets


def run_mypy_check(repo_root: Path, target_dirs: tuple[Path, ...]) -> list[GateViolation]:
    if not (repo_root / "pyproject.toml").is_file():
        return []
    dirs = target_dirs if target_dirs else list_module_dirs(repo_root)
    targets: list[str] = []
    first_rel = ""
    for mod_dir in dirs:
        pkg_dir = find_module_package_dir(mod_dir)
        if pkg_dir is None:
            continue
        if not first_rel:
            first_rel = mod_dir.relative_to(repo_root).as_posix()
        targets.extend(_collect_module_mypy_targets(mod_dir, pkg_dir))
    if not targets:
        return []
    cmd = [_tool_executable("mypy"), "--config-file", str(repo_root / "pyproject.toml"), *targets]
    env = _build_python_env(repo_root, dirs[0] if len(dirs) == 1 else None)
    proc = subprocess.run(cmd, cwd=repo_root, env=env, capture_output=True, text=True, check=False)
    if proc.returncode == 0:
        return []
    return [_tool_violation("MYPY_ERROR", first_rel, proc.stdout or proc.stderr)]


def _run_pytest_dirs(
    repo_root: Path,
    test_dirs: list[Path],
    single_module_dir: Path | None,
) -> tuple[bool, str]:
    cfg = str(repo_root / "pyproject.toml")
    cmd = [_tool_executable("pytest"), "-c", cfg, "--rootdir", str(repo_root)]
    for tests_dir in test_dirs:
        if (tests_dir / "fixtures").is_dir():
            cmd.extend(["--ignore", str(tests_dir / "fixtures")])
    cmd.extend([*(str(item) for item in test_dirs), "-q"])
    env = _build_python_env(repo_root, single_module_dir)
    proc = subprocess.run(cmd, cwd=repo_root, env=env, capture_output=True, text=True, check=False)
    return (proc.returncode == 0, proc.stdout or proc.stderr)


def run_pytest_for_module(repo_root: Path, module_dir: Path) -> tuple[bool, str]:
    tests_dir = module_dir / "tests"
    if not tests_dir.is_dir() or not list(tests_dir.glob("test_*.py")):
        return (True, "no tests")
    return _run_pytest_dirs(repo_root, [tests_dir], module_dir)


def run_pytest_check(repo_root: Path, target_dirs: tuple[Path, ...]) -> list[GateViolation]:
    if not (repo_root / "pyproject.toml").is_file():
        return []
    dirs = target_dirs if target_dirs else list_module_dirs(repo_root)
    test_dirs = [
        mod_dir / "tests"
        for mod_dir in dirs
        if (mod_dir / "tests").is_dir() and list((mod_dir / "tests").glob("test_*.py"))
    ]
    if not test_dirs:
        return []
    passed, output = _run_pytest_dirs(repo_root, test_dirs, dirs[0] if len(dirs) == 1 else None)
    if passed:
        return []
    first_rel = test_dirs[0].parent.relative_to(repo_root).as_posix()
    return [_tool_violation("TEST_FAILURE", first_rel, output)]


def run_lock_check(repo_root: Path) -> list[GateViolation]:
    if not (repo_root / "pyproject.toml").is_file() or not (repo_root / "uv.lock").is_file():
        return []
    env = _build_uv_env(repo_root)
    cmd = [_uv_executable(repo_root), "lock", "--check", "--offline"]
    proc = subprocess.run(cmd, cwd=repo_root, env=env, capture_output=True, text=True, check=False)
    if proc.returncode == 0:
        return []
    return [_tool_violation("LOCK_DRIFT", "uv.lock", proc.stderr or proc.stdout)]


def run_uv_sync(repo_root: Path) -> int:
    env = _build_uv_env(repo_root)
    env["UV_PROJECT_ENVIRONMENT"] = str(repo_root / ".runtime" / "venv")
    cmd = [_uv_executable(repo_root), "sync", "--all-packages", "--frozen"]
    proc = subprocess.run(cmd, cwd=repo_root, env=env, check=False)
    return proc.returncode


def run_passthrough_command(repo_root: Path, command: list[str]) -> int:
    resolved_cmd = [_tool_executable(command[0]), *command[1:]]
    proc = subprocess.run(resolved_cmd, cwd=repo_root, check=False)
    return proc.returncode


def _count_staging_files(staging_dir: Path) -> int:
    if not staging_dir.is_dir():
        return 0
    return sum(1 for item in staging_dir.rglob("*") if item.is_file())


def _start_staging_watcher(
    staging_dir: Path,
) -> tuple[threading.Event, threading.Thread, list[int]]:
    stop_event = threading.Event()
    counts: list[int] = [0]

    def _watch() -> None:
        while not stop_event.is_set():
            current = _count_staging_files(staging_dir)
            counts[0] = max(counts[0], current)
            time.sleep(STAGING_POLL_INTERVAL_SECONDS)

    watcher = threading.Thread(target=_watch, daemon=True)
    watcher.start()
    return (stop_event, watcher, counts)


def run_selftest_watched(
    repo_root: Path,
    script_name: str,
    tmp_root: Path,
    report_path: Path,
) -> tuple[int, str, int, int]:
    staging_dir = tmp_root / ".staging"
    cmd = [
        _tool_executable(script_name),
        "self-test",
        "--root",
        str(tmp_root),
        "--cache-root",
        str(repo_root / ".runtime"),
        "--report",
        str(report_path),
    ]
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    stop_event, watcher, counts = _start_staging_watcher(staging_dir)
    try:
        proc = subprocess.run(
            cmd,
            cwd=repo_root,
            env=env,
            capture_output=True,
            text=True,
            timeout=SELFTEST_TIMEOUT_SECONDS,
            check=False,
        )
    finally:
        stop_event.set()
        watcher.join(timeout=WATCHER_JOIN_TIMEOUT_SECONDS)
    end_count = _count_staging_files(staging_dir)
    peak_count = max(counts[0], end_count)
    return (proc.returncode, proc.stderr or proc.stdout, peak_count, end_count)
