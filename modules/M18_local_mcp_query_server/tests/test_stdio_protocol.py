import asyncio
import json
import subprocess
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, stdio_client
from mcp.types import CallToolResult, TextContent

from m02_runtime.api import open_runtime
from m02_runtime.contracts import JsonValue, RuntimeOpenRequest
from m14_knowledge_store.api import write_sample_pack
from m18_mcp_server.contracts import EXPECTED_TOOL_NAMES, INVALID_TOPIC_MESSAGE, McpToolResult


def _installed_mcp_exe() -> Path:
    scripts_dir = Path(sys.executable).parent
    for name in ("rag-forge-mcp.exe", "rag-forge-mcp"):
        candidate = scripts_dir / name
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(scripts_dir)


def _parse_call(call_result: object) -> McpToolResult:
    assert isinstance(call_result, CallToolResult)
    texts = [block.text for block in call_result.content if isinstance(block, TextContent)]
    assert texts
    return McpToolResult.model_validate_json(texts[0])


async def _verify_search_and_doc(session: ClientSession) -> None:
    search = _parse_call(
        await session.call_tool(
            "search_knowledge_pack",
            {"topic_slug": "sample-pack", "query": "hybrid search", "top_k": 3},
        )
    )
    assert search.ok is True
    assert search.untrusted_content is True
    assert isinstance(search.data, dict)
    hits = search.data["hits"]
    assert isinstance(hits, list)
    assert len(hits) == 3
    doc = _parse_call(
        await session.call_tool(
            "get_source_document",
            {"topic_slug": "sample-pack", "canonical_id": "url:samplea000000000"},
        )
    )
    assert doc.ok is True
    assert doc.untrusted_content is True
    assert isinstance(doc.data, dict)
    assert "# Sample Source A" in str(doc.data["markdown"])


async def _exercise_session(params: StdioServerParameters) -> None:
    async with (
        stdio_client(params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()
        listed = await session.list_tools()
        assert tuple(tool.name for tool in listed.tools) == EXPECTED_TOOL_NAMES
        packs = _parse_call(await session.call_tool("list_knowledge_packs", {}))
        assert packs.ok is True
        await _verify_search_and_doc(session)
        manifest = _parse_call(
            await session.call_tool("get_provenance_manifest", {"topic_slug": "sample-pack"})
        )
        assert manifest.ok is True
        assert manifest.untrusted_content is False
        bad = _parse_call(
            await session.call_tool(
                "search_knowledge_pack",
                {"topic_slug": "../secrets", "query": "secret"},
            )
        )
        assert bad.ok is False
        assert bad.error_message == INVALID_TOPIC_MESSAGE


def test_stdio_client_session_end_to_end(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    secret_val = "sk-TEST-DUMMY-123"
    (config_dir / "secrets.env").write_text(
        f"RAG_FORGE_LLM_API_KEY={secret_val}\n",
        encoding="utf-8",
    )
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="mcp")) as context:
        write_sample_pack(context, "sample-pack")
    params = StdioServerParameters(
        command=str(_installed_mcp_exe()),
        args=["serve"],
        cwd=tmp_path,
        env={"PYTHONUTF8": "1"},
    )
    asyncio.run(_exercise_session(params))
    log_files = list((tmp_path / "app-runtime-logs").rglob("*.jsonl"))
    assert log_files
    combined = "\n".join(path.read_text(encoding="utf-8") for path in log_files)
    assert '"M18"' in combined
    assert secret_val not in combined


def _send_jsonrpc(proc: subprocess.Popen[bytes], payload: dict[str, JsonValue]) -> None:
    assert proc.stdin is not None
    proc.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))
    proc.stdin.flush()


def _recv_jsonrpc(proc: subprocess.Popen[bytes]) -> dict[str, JsonValue]:
    assert proc.stdout is not None
    line = proc.stdout.readline()
    assert line
    parsed = json.loads(line.decode("utf-8"))
    assert isinstance(parsed, dict)
    return parsed


def _wire_requests() -> tuple[dict[str, JsonValue], ...]:
    return (
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "wire-test", "version": "1.0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "list_knowledge_packs", "arguments": {}},
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "search_knowledge_pack",
                "arguments": {"topic_slug": "sample-pack", "query": "hybrid search", "top_k": 3},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "search_knowledge_pack",
                "arguments": {"topic_slug": "../secrets", "query": "secret"},
            },
        },
    )


def _exchange_wire(proc: subprocess.Popen[bytes]) -> list[dict[str, JsonValue]]:
    replies: list[dict[str, JsonValue]] = []
    for req in _wire_requests():
        _send_jsonrpc(proc, req)
        if "id" in req:
            replies.append(_recv_jsonrpc(proc))
    return replies


def test_stdio_raw_wire_contains_only_jsonrpc_replies(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="mcp")) as context:
        write_sample_pack(context, "sample-pack")
    proc = subprocess.Popen(
        [str(_installed_mcp_exe()), "serve"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=tmp_path,
    )
    try:
        replies = _exchange_wire(proc)
        assert proc.stdin is not None
        proc.stdin.close()
        assert proc.stdout is not None
        assert proc.stderr is not None
        trailing_stdout = proc.stdout.read()
        stderr_bytes = proc.stderr.read()
        exit_code = proc.wait(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
    assert [r.get("id") for r in replies] == [1, 2, 3, 4, 5]
    assert all(r.get("jsonrpc") == "2.0" and "result" in r for r in replies)
    assert trailing_stdout == b""
    assert stderr_bytes == b""
    assert exit_code == 0
