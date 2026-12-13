import json
import os
from pathlib import Path

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import JsonValue
from m18_mcp_server.contracts import MODULE_ID, SERVER_NAME

VENV_FOLDER: str = "venv"
WINDOWS_SCRIPTS_FOLDER: str = "Scripts"
POSIX_BIN_FOLDER: str = "bin"
WINDOWS_EXECUTABLE_NAME: str = "rag-forge-mcp.exe"
POSIX_EXECUTABLE_NAME: str = "rag-forge-mcp"


def mcp_executable_path(runtime_dir: Path, *, is_windows: bool | None = None) -> Path:
    use_windows = (os.name == "nt") if is_windows is None else is_windows
    bin_dir = WINDOWS_SCRIPTS_FOLDER if use_windows else POSIX_BIN_FOLDER
    exe_name = WINDOWS_EXECUTABLE_NAME if use_windows else POSIX_EXECUTABLE_NAME
    return runtime_dir.resolve() / VENV_FOLDER / bin_dir / exe_name


def build_client_config(
    context: RuntimeContext,
    *,
    is_windows: bool | None = None,
) -> dict[str, JsonValue]:
    command_path = mcp_executable_path(context.paths.runtime_dir, is_windows=is_windows)
    args_list: list[JsonValue] = ["serve"]
    env_map: dict[str, JsonValue] = {"PYTHONUTF8": "1"}
    server_entry: dict[str, JsonValue] = {
        "command": str(command_path),
        "args": args_list,
        "cwd": str(context.paths.repo_root.resolve()),
        "env": env_map,
    }
    return {"mcpServers": {SERVER_NAME: server_entry}}


def format_client_config(context: RuntimeContext) -> str:
    payload = build_client_config(context)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "client_config_printed",
        {"repo_root": context.paths.repo_root.as_posix()},
    )
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
