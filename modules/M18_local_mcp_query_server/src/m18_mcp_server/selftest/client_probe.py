import asyncio
import json
import subprocess
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, stdio_client
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel

from m02_runtime.contracts import JsonValue
from m18_mcp_server.contracts import EXPECTED_TOOL_NAMES, SERVER_NAME, McpToolResult


class ProbeError(RuntimeError):
    @classmethod
    def because(cls, detail: str) -> "ProbeError":
        return cls(detail)


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str
    passed: bool
    expected: str | None = None
    actual: str | None = None


class SessionTranscript(BaseModel, frozen=True, extra="forbid"):
    tool_names: tuple[str, ...]
    search_result: McpToolResult
    search_structured_untrusted: bool
    document_result: McpToolResult
    manifest_result: McpToolResult
    invalid_slug_result: McpToolResult


def installed_mcp_executable() -> Path:
    scripts_dir = Path(sys.executable).parent
    for name in ("rag-forge-mcp.exe", "rag-forge-mcp"):
        candidate = scripts_dir / name
        if candidate.is_file():
            return candidate
    raise ProbeError


def parse_tool_result(call_result: object) -> McpToolResult:
    if not isinstance(call_result, CallToolResult):
        raise ProbeError
    texts = [block.text for block in call_result.content if isinstance(block, TextContent)]
    if not texts:
        raise ProbeError
    parsed = McpToolResult.model_validate_json(texts[0])
    if call_result.structured_content is not None:
        structured = McpToolResult.model_validate(call_result.structured_content)
        if structured != parsed:
            raise ProbeError
    return parsed


async def _collect_transcript(params: StdioServerParameters) -> SessionTranscript:
    async with (
        stdio_client(params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()
        listed = await session.list_tools()
        tool_names = tuple(tool.name for tool in listed.tools)
        search_raw = await session.call_tool(
            "search_knowledge_pack",
            {"topic_slug": "sample-pack", "query": "hybrid search", "top_k": 3},
        )
        doc_raw = await session.call_tool(
            "get_source_document",
            {"topic_slug": "sample-pack", "canonical_id": "url:samplea000000000"},
        )
        manifest_raw = await session.call_tool(
            "get_provenance_manifest",
            {"topic_slug": "sample-pack"},
        )
        bad_raw = await session.call_tool(
            "search_knowledge_pack",
            {"topic_slug": "../secrets", "query": "secret"},
        )
    structured = search_raw.structured_content if isinstance(search_raw, CallToolResult) else None
    untrusted_flag = bool((structured or {}).get("untrusted_content") is True)
    return SessionTranscript(
        tool_names=tool_names,
        search_result=parse_tool_result(search_raw),
        search_structured_untrusted=untrusted_flag,
        document_result=parse_tool_result(doc_raw),
        manifest_result=parse_tool_result(manifest_raw),
        invalid_slug_result=parse_tool_result(bad_raw),
    )


def run_live_session_transcript(mcp_exe: Path, app_root: Path) -> SessionTranscript:
    params = StdioServerParameters(
        command=str(mcp_exe),
        args=["serve"],
        cwd=app_root,
        env={"PYTHONUTF8": "1"},
    )
    return asyncio.run(_collect_transcript(params))


def _send_jsonrpc(proc: subprocess.Popen[bytes], payload: dict[str, JsonValue]) -> None:
    if proc.stdin is None:
        raise ProbeError
    proc.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))
    proc.stdin.flush()


def _recv_jsonrpc(proc: subprocess.Popen[bytes]) -> dict[str, JsonValue]:
    if proc.stdout is None:
        raise ProbeError
    line = proc.stdout.readline()
    if not line:
        raise ProbeError
    parsed = json.loads(line.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ProbeError
    return parsed


def _exchange_wire_messages(proc: subprocess.Popen[bytes]) -> list[dict[str, JsonValue]]:
    _send_jsonrpc(
        proc,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "selftest-wire", "version": "1.0"},
            },
        },
    )
    r1 = _recv_jsonrpc(proc)
    _send_jsonrpc(proc, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    _send_jsonrpc(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    r2 = _recv_jsonrpc(proc)
    _send_jsonrpc(
        proc,
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "list_knowledge_packs", "arguments": {}},
        },
    )
    r3 = _recv_jsonrpc(proc)
    return [r1, r2, r3]


def probe_raw_wire_purity(mcp_exe: Path, app_root: Path) -> tuple[bool, str]:
    proc = subprocess.Popen(
        [str(mcp_exe), "serve"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=app_root,
    )
    try:
        replies = _exchange_wire_messages(proc)
        if proc.stdin is None or proc.stdout is None or proc.stderr is None:
            return (False, "missing stdio pipes")
        proc.stdin.close()
        trailing = proc.stdout.read()
        exit_code = proc.wait(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
    ids_ok = [item.get("id") for item in replies] == [1, 2, 3]
    valid_rpc = all(item.get("jsonrpc") == "2.0" and "result" in item for item in replies)
    clean_end = trailing == b"" and exit_code == 0
    passed = ids_ok and valid_rpc and clean_end
    return (passed, f"ids_ok={ids_ok}, trailing_bytes={len(trailing)}, rc={exit_code}")


async def _list_tools_over_stdio(params: StdioServerParameters) -> tuple[str, ...]:
    async with (
        stdio_client(params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()
        listed = await session.list_tools()
        return tuple(tool.name for tool in listed.tools)


def probe_mcp_config_boot(mcp_exe: Path, real_repo_root: Path) -> tuple[bool, str]:
    proc = subprocess.run(
        [str(mcp_exe), "print-client-config"],
        cwd=real_repo_root,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if proc.returncode != 0:
        return (False, f"print-client-config exited {proc.returncode}")
    parsed = json.loads(proc.stdout)
    entry = parsed["mcpServers"][SERVER_NAME]
    command = str(entry["command"])
    args = [str(item) for item in entry["args"]]
    cwd = str(entry["cwd"])
    env = {str(k): str(v) for k, v in entry["env"].items()}
    if any(name in command for name in ("run.bat", "run.sh", "run.command")):
        return (False, f"command used launcher: {command}")
    params = StdioServerParameters(command=command, args=args, cwd=cwd, env=env)
    tools = asyncio.run(_list_tools_over_stdio(params))
    passed = tools == EXPECTED_TOOL_NAMES
    return (passed, f"tools={list(tools)}")
