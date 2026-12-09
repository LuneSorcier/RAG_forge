import platform
import re
import shutil
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from m01_quality_gate.discovery import find_module_dir
from m01_quality_gate.runner import run_passthrough_command, run_uv_sync

MODULE_VERB_PATTERN: re.Pattern[str] = re.compile(r"^m(\d{2})$", re.IGNORECASE)
AVAILABLE_VERBS_MESSAGE: str = (
    "Available verbs: verify MNN | verify all | gate [check|tree-hash|new-module] | "
    "clean-copy <dest> | provision | mcp-config | mNN <words>\n"
)


def platform_fingerprint(repo_root: Path) -> str:
    return f"os={sys.platform}\narch={platform.machine()}\npath={repo_root.resolve()}\n"


def _is_active_venv(venv_dir: Path) -> bool:
    try:
        return Path(sys.executable).resolve().is_relative_to(venv_dir.resolve())
    except OSError:
        return False


def ensure_platform_venv(
    repo_root: Path,
    *,
    sync_runner: Callable[[Path], int] | None = None,
) -> bool:
    runtime_dir = repo_root / ".runtime"
    platform_file = runtime_dir / "platform.txt"
    expected = platform_fingerprint(repo_root)
    if platform_file.is_file() and platform_file.read_text(encoding="utf-8") == expected:
        return False
    venv_dir = runtime_dir / "venv"
    if venv_dir.is_dir() and not _is_active_venv(venv_dir):
        shutil.rmtree(venv_dir)
    if sync_runner is not None:
        sync_runner(repo_root)
    elif (repo_root / "pyproject.toml").is_file():
        run_uv_sync(repo_root)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    platform_file.write_text(expected, encoding="utf-8")
    return True


def is_module_built(repo_root: Path, module_id: str) -> bool:
    mod_dir = find_module_dir(repo_root, module_id)
    return mod_dir is not None and (mod_dir / "pyproject.toml").is_file()


def _require_built(repo_root: Path, module_id: str) -> bool:
    if is_module_built(repo_root, module_id):
        return True
    sys.stdout.write(f"Not available yet: module {module_id} is not built\n")
    return False


def _dispatch_no_verb(repo_root: Path) -> int:
    if not is_module_built(repo_root, "M17"):
        sys.stdout.write(AVAILABLE_VERBS_MESSAGE)
        return 0
    provision_marker = repo_root / ".runtime" / "provisioned.txt"
    if not provision_marker.is_file() and is_module_built(repo_root, "M16"):
        code = run_passthrough_command(repo_root, ["rag-forge", "doctor", "--provision"])
        if code != 0:
            return code
        provision_marker.parent.mkdir(parents=True, exist_ok=True)
        provision_marker.write_text("ok\n", encoding="utf-8")
    return run_passthrough_command(repo_root, ["rag-forge-web"])


def _dispatch_gate_verbs(repo_root: Path, verb: str, rest: list[str]) -> int | None:
    gate_args: list[str] | None = None
    if verb == "verify":
        gate_args = ["accept", "--all"] if rest == ["all"] else ["accept", *rest]
    elif verb == "gate":
        gate_args = rest if rest else ["check"]
    elif verb == "clean-copy":
        gate_args = ["clean-copy", *rest]
    if gate_args is None:
        return None
    return run_passthrough_command(repo_root, ["rag-forge-gate", *gate_args])


def _resolve_app_command(verb: str, rest: list[str]) -> tuple[str, list[str]]:
    if verb == "provision":
        return ("M16", ["rag-forge", "doctor", "--provision"])
    if verb == "mcp-config":
        return ("M18", ["rag-forge-mcp", "print-client-config"])
    match = MODULE_VERB_PATTERN.match(verb)
    if match is not None:
        return (f"M{match.group(1)}", [f"rag-forge-m{match.group(1)}", *rest])
    return ("M16", ["rag-forge", verb, *rest])


def _dispatch_app_verbs(repo_root: Path, verb: str, rest: list[str]) -> int:
    required_module, command = _resolve_app_command(verb, rest)
    if not _require_built(repo_root, required_module):
        return 1
    return run_passthrough_command(repo_root, command)


def dispatch_verb(
    repo_root: Path,
    words: Sequence[str],
    *,
    sync_runner: Callable[[Path], int] | None = None,
) -> int:
    ensure_platform_venv(repo_root, sync_runner=sync_runner)
    word_list = list(words)
    if not word_list:
        return _dispatch_no_verb(repo_root)
    verb = word_list[0]
    rest = word_list[1:]
    gate_exit = _dispatch_gate_verbs(repo_root, verb, rest)
    if gate_exit is not None:
        return gate_exit
    return _dispatch_app_verbs(repo_root, verb, rest)
