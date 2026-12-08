# FastAPI Local Web UI with SSE and Dedicated Stdio MCP Query Server

Status: accepted

The local operator interface uses FastAPI serving self-contained static HTML/JS with Server-Sent Events over the headless CLI/orchestrator core (`M11`), and local AI integration is provided by a dedicated read-only stdio MCP Server (`M13`) reading directly across `M10`'s query seam.

## Considered Options

- **Streamlit vs. FastAPI + Bundled Static HTML/JS:** Streamlit's top-to-bottom script rerun model complicates multi-hour background crawls, interactive Review-Plan pause/resume, live 1-source-at-a-time streaming telemetry, and Visible Browser Handoff prompts. FastAPI with zero-build static HTML/JS keeps browser UX reactive without introducing Node.js or npm into the portable runtime.
- **Embedded HTTP MCP vs. Dedicated Stdio MCP Module:** A standalone stdio MCP module (`M13`) lets Claude Desktop, Cursor, and Antigravity query any `knowledge-bases/<topic-slug>/` pack without requiring the Web UI server to be running.

## Consequences

- `run.bat` and `run.sh` require only `uv` and Python (no Node.js toolchain) to launch the local Web UI on `127.0.0.1`.
- Every Web UI action remains backed by the same deterministic headless seams tested in `M10` and `M11`.

## Amendment (2026-12-08, architecture audit)

- **Module numbers:** under the 18-module plan, the orchestrator is `M15`, the CLI is `M16`, the Web UI is `M17`, the MCP server is `M18`, and the query seam is `M14`'s read-only reader.
- **Launchers:** `run.bat`, `run.sh` and `run.command` are owned by `M01`.
- **Web UI:** binds `127.0.0.1`, checks the Host header, and requires a per-launch token on every state-changing request. SSE uses `sse-starlette`.
- **MCP client config:** it starts the virtual environment's `rag-forge-mcp serve` directly, never through a launcher, so nothing but protocol messages reaches standard output.
