# 12: M12 Local Web UI and Bootstrappers

**What to build:** A zero-build FastAPI + bundled static HTML/JS local Web UI served on loopback over M11's orchestrator seam—providing a guided first-run LLM/config setup wizard, Full-Auto prompt form with Depth Profile picker, optional Review-Plan interactive source checklist, live Server-Sent Events progress and single-file staging monitor, Visible Browser Handoff notification flow, and an interactive Hybrid Retrieval playground—packaged with self-bootstrapping Windows and macOS/Linux launcher scripts that automatically install `uv`, pinned Python, dependencies, and Playwright browsers into the relative runtime directory.

**Blocked by:** 01: M01 Quality Gate and Workspace Guard, 02: M02 Runtime Config and Observability, 11: M11 Stream Pipeline Orchestrator and CLI

**Status:** ready-for-agent

- [ ] Launching the local server serves the complete self-contained Web UI on loopback with zero Node.js or external frontend CDN dependencies.
- [ ] Starting a Full-Auto or Review-Plan build via the HTTP/SSE interface streams real-time per-source status updates, supports unchecking sources before confirming a Review-Plan run, and exposes search results from finished Knowledge Packs.
- [ ] The first-run setup flow writes valid git-ignored runtime configuration and secrets without exposing API keys back in logs or responses.
- [ ] Both Windows and POSIX bootstrap launchers resolve strictly relative paths, auto-bootstrap `uv` and pinned dependencies, contain zero forbidden comments (allowing only line-1 POSIX bash shebang in the Unix launcher), and pass shell/syntax verification.
- [ ] Module passes its automated HTTP/SSE acceptance test and clears the M01 quality gate.
