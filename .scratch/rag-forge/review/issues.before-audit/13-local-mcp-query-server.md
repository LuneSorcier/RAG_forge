# 13: M13 Local MCP Query Server

**What to build:** A standalone read-only local stdio Model Context Protocol (MCP) server exposing any generated Knowledge Pack directly to local AI clients (Claude Desktop, Cursor, Antigravity) across M10's query interface via four typed tools: listing available Knowledge Packs, running Hybrid Retrieval queries with citations, retrieving a committed source's structured Markdown document, and reading a Knowledge Pack's Provenance Manifest.

**Blocked by:** 01: M01 Quality Gate and Workspace Guard, 02: M02 Runtime Config and Observability, 03: M03 LLM and Embedding Engine, 10: M10 Dual Knowledge Pack Store

**Status:** ready-for-agent

- [ ] Starting the stdio MCP server and sending MCP JSON-RPC initialize, tool-list, and tool-call messages over stdin/stdout returns strictly typed responses for `list_knowledge_packs`, `search_knowledge_pack`, `get_source_document`, and `get_provenance_manifest`.
- [ ] Querying a relocated Knowledge Pack through `search_knowledge_pack` returns ranked hybrid snippets with source title, canonical identity, page/section reference, and relevance score without needing the Web UI running.
- [ ] Path-traversal or unknown topic-slug inputs are rejected deterministically with structured MCP error responses without exposing files outside the Knowledge Pack directory.
- [ ] Module passes its deterministic stdio JSON-RPC acceptance test and clears the M01 quality gate.
