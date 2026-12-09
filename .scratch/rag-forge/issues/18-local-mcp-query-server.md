# 18: M18 Local MCP Query Server

Status: ready-for-agent
Blocked by: 01, 02, 14
Golden SHA-256: 9cc794679c22dfe6e1a42b9f7b8fd23ef1988753a2aa7b4860520f3ec6833e64

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M18 — Local MCP Query Server". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Exposes M14's read-only Knowledge Pack reader over a stdio MCP server with four slug-validated tools, file-only logging, and a client configuration printer.

- **Rules:** - **Slugs.** A slug must match `^[a-z0-9-]{1,80}$` and resolve inside `knowledge-bases/`; anything else gets "invalid topic name".
  - **Reader.** Packs are opened with `open_pack_reader(context, slug, default_engine_factory(context))`.
  - **Untrusted content.** Search and document results set `untrusted_content: true`.
  - **Failures.** Errors are caught in `tools.py` and returned as `ok: false`.
  - **Client config.** `print-client-config` prints a JSON snippet whose `command` is the absolute path of `.runtime/venv`'s `rag-forge-mcp` executable, with `args: ["serve"]`, `cwd` set to the app folder, and `env` with `PYTHONUTF8=1`. It never goes through the launcher. After moving the app folder, run it again.

## Interface

- **Folder:** `modules/M18_local_mcp_query_server/`, package `m18_mcp_server`
- **Depends On:** M02, M14 (runtime library: mcp).
- **Input Contract:** `McpSearchPackArgs(topic_slug: str, query: str, top_k: int | None = None)`; `McpGetSourceArgs(topic_slug: str, canonical_id: CanonicalSourceId)`; `McpPackArgs(topic_slug: str)`.
- **Output Contract:** - **Entry functions:** `api.create_server(context: RuntimeContext) -> FastMCP` and `api.main() -> None`, which serves both `rag-forge-mcp` and `rag-forge-m18`.
  - **Commands:** `rag-forge-mcp serve` and `print-client-config`.
  - **Tools:** `list_knowledge_packs`, `search_knowledge_pack`, `get_source_document` and `get_provenance_manifest`.
  - **Models:**
    - `McpKnowledgePackEntry(topic_slug: str, source_count: int, chunk_count: int, embedding_model: str)`
    - `McpToolResult(ok: bool, tool_name: str, untrusted_content: bool, data: JsonValue, error_message: str | None = None)`

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M18 ACCEPTANCE: PASS (10/10 checks)`.

- **Command:** `run.bat verify M18`.
- **Checks (10):**
  1. `[PASS] The server started and offered 4 tools`
  2. `[PASS] The search tool returned 3 results from the sample pack, each with title, page and score`
  3. `[PASS] The document tool returned the full text of Sample Source A`
  4. `[PASS] The manifest tool listed 3 saved sources and 1 rejected source`
  5. `[PASS] The topic name "../secrets" was refused with "invalid topic name"`
  6. `[PASS] Nothing except the server's replies was sent over its connection to the AI app`
  7. `[PASS] The setup command printed by mcp-config starts the server, and it offers 4 tools`
  8. `[PASS] Search results are marked as untrusted text for the AI app`
  9. `[PASS] All automated tests of this module passed`
  10. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M18 ACCEPTANCE: PASS (10/10 checks)`, then `RUNTIME LOG: <path>`.
- **Manual check:** run `run.bat mcp-config`. Paste the printed snippet into Claude Desktop's settings, restart Claude Desktop, and ask "List my knowledge packs". Claude names your packs.

## Definition of done

- [ ] First step: run `run.bat gate new-module M18 local_mcp_query_server`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M18_local_mcp_query_server/tests/acceptance.golden.txt`. `run.bat verify M18` refuses to run if that file changes.
- [ ] `run.bat gate check M18` ends with `GATE: PASS`.
- [ ] `run.bat verify M18` ends with `M18 ACCEPTANCE: PASS (10/10 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M18_local_mcp_query_server/agent-logs/18-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M18`.

## Comments
