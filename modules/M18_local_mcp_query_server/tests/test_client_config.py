import json
import subprocess
import sys
from pathlib import Path

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m18_mcp_server.config_printer import build_client_config, mcp_executable_path

CLI_TIMEOUT_SECONDS: int = 60


def _installed_mcp_exe() -> Path:
    scripts_dir = Path(sys.executable).parent
    for name in ("rag-forge-mcp.exe", "rag-forge-mcp"):
        candidate = scripts_dir / name
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(scripts_dir)


def test_build_client_config_structure_and_no_launcher(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="mcp")) as context:
        config = build_client_config(context)
    assert isinstance(config, dict)
    servers = config["mcpServers"]
    assert isinstance(servers, dict)
    entry = servers["rag-forge"]
    assert isinstance(entry, dict)
    command = entry["command"]
    assert isinstance(command, str)
    assert Path(command).is_absolute()
    assert "run.bat" not in command
    assert "run.sh" not in command
    assert "run.command" not in command
    assert entry["args"] == ["serve"]
    assert entry["cwd"] == str(tmp_path.resolve())
    assert entry["env"] == {"PYTHONUTF8": "1"}


def test_client_config_windows_and_posix_paths(tmp_path: Path) -> None:
    runtime_dir = tmp_path / ".runtime"
    win_path = mcp_executable_path(runtime_dir, is_windows=True)
    posix_path = mcp_executable_path(runtime_dir, is_windows=False)
    assert win_path == runtime_dir / "venv" / "Scripts" / "rag-forge-mcp.exe"
    assert posix_path == runtime_dir / "venv" / "bin" / "rag-forge-mcp"


def test_client_config_follows_moved_app_folder(tmp_path: Path) -> None:
    folder_a = tmp_path / "app_a"
    folder_b = tmp_path / "app_b"
    (folder_a / "config").mkdir(parents=True)
    (folder_b / "config").mkdir(parents=True)
    with open_runtime(RuntimeOpenRequest(repo_root=folder_a, process_kind="mcp")) as ctx_a:
        cfg_a = build_client_config(ctx_a)
    with open_runtime(RuntimeOpenRequest(repo_root=folder_b, process_kind="mcp")) as ctx_b:
        cfg_b = build_client_config(ctx_b)
    servers_a = cfg_a["mcpServers"]
    servers_b = cfg_b["mcpServers"]
    assert isinstance(servers_a, dict)
    assert isinstance(servers_b, dict)
    entry_a = servers_a["rag-forge"]
    entry_b = servers_b["rag-forge"]
    assert isinstance(entry_a, dict)
    assert isinstance(entry_b, dict)
    assert entry_a["cwd"] == str(folder_a.resolve())
    assert entry_b["cwd"] == str(folder_b.resolve())
    assert str(folder_b.resolve()) in str(entry_b["command"])


def test_cli_print_client_config_outputs_valid_json_and_logs(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    exe = _installed_mcp_exe()
    proc = subprocess.run(
        [str(exe), "print-client-config"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=CLI_TIMEOUT_SECONDS,
        check=False,
    )
    assert proc.returncode == 0
    assert proc.stderr == ""
    parsed = json.loads(proc.stdout)
    entry = parsed["mcpServers"]["rag-forge"]
    assert entry["args"] == ["serve"]
    assert entry["cwd"] == str(tmp_path.resolve())
    assert entry["env"] == {"PYTHONUTF8": "1"}
    log_files = list((tmp_path / "app-runtime-logs").rglob("*.jsonl"))
    assert log_files
    combined = "\n".join(path.read_text(encoding="utf-8") for path in log_files)
    assert '"M18"' in combined
    assert "client_config_printed" in combined


def test_cli_unknown_verb_writes_stderr_only(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    exe = _installed_mcp_exe()
    proc = subprocess.run(
        [str(exe), "unknown-verb"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=CLI_TIMEOUT_SECONDS,
        check=False,
    )
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert proc.stderr.strip()
