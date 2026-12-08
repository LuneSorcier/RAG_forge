# EGM Stage 8: Intermediate Zoom-Out Report

- **Target:** `.scratch/rag-forge/spec.md`, lines 1-861 (the feature spec and the detailed plan as received).
- **Reviewer:** `egm:egm-zoom-out`, Review mode, against `zoom-out-standard.md`.
- **Inputs:** the target, GLOSSARY.md, ADRs 0001-0004, the three config files, .gitignore, the 13 original tickets, and the Stage 5, 6 and 7 reports.
- **Verdict:** the spec does not pass the Zoom-Out Standard. Eight root causes (A1-A8) account for about two-thirds of the roughly 170 earlier findings. Most of the fixes remove machinery rather than add it.

## A. Root causes, ranked by how many findings each closes

| ID | Severity | Root cause | Simplest fix proposed | Closes (approx.) |
|----|----------|-----------|----------------------|------------------|
| A1 | 🔴 | Types are owned by the modules that produce them, so imports chain: undeclared dependencies (M10, M12, M13), a self-contradicting rule 281, an untyped importlib seam, and whole library stacks pulled in transitively | A data-only contracts module directly after the gate. Pipeline modules import only that module, and only the composition roots import other modules' package roots. No importlib. | 17 |
| A2 | 🔴 | M07 extended access is the largest source of complexity. It reaches into four other modules, adds a second writer to `.staging/`, and its config describes mirror sites although line 25 talks about institutional portals | Defer M07 out of v1, which needs the owner's sign-off. If it is kept: it returns URLs and headers only and never writes files; it is injected by constructor; Full-Auto never waits for a human. | 14 |
| A3 | 🔴 | Verification has no single path that is installed first, has one shape, and is judged by a shared harness. Launchers arrive in M12, there are about 13 command forms, every module grades itself, and nobody sees the exit code | Launchers in the first ticket. One command, `run verify MXX`, and `run verify all`, which re-runs earlier modules. One frozen harness in the gate module prints named checks and one RESULT line. | 22 |
| A4 | 🟡 | Several locations have more than one writer: `.staging/`, the pack folder and `runtime_config.yaml`. The spec claims an atomic commit across separate stores, and `run_id` has no stated source | One owner per location. State crosses modules only in a frozen RunContext. SQLite is the only source of truth and the other files are regenerated from it. The raw file is deleted once extraction returns. The budget counts committed sources. | 18 |
| A5 | 🟡 | Neither logging layer is defined, wired or tested. `module_agent` is a runtime stream, which contradicts the glossary. Empty `agent-logs/` folders are not committed by git. MCP logs go to stdout | Runtime: `app-runtime-logs/<run_id>.jsonl`, one writer, redacted, every event tagged with `module_id`. Agent: a committed Markdown entry per ticket from a template, plus a seed file. The harness checks both layers. | 6 |
| A6 | 🟡 | The comment ban has nothing to replace what comments did. Two strict type checkers run with no way to suppress either. Some config settings do nothing under the ban. `.pyi`, web assets and root files are not scanned. FastMCP and FastAPI read descriptions from docstrings | Size limits (C90, PL, file length) and `ruff format --check`. `Field(description=...)` and an explicit `description=` on MCP tools and routes. The "why" goes in the agent log. mypy only. | 9 |
| A7 | 🟡 | Modules are oversized because of their scope, not because there are too few of them: 13 providers, two LLM code paths, five hand-built extractors, an in-process "hard" timeout, and no named libraries | A small v1 provider set. One OpenAI-compatible LLM adapter. Named extraction libraries. A killable child process. Topic relevance dropped from M09, or moved to the orchestrator using embeddings. | 15 |
| A8 | 🟡 | The operator relies on claims the mechanisms don't deliver: "100% offline", "zero manual setup", "never leaks credentials", "atomic", and `finally` surviving a kill | Text-only fixes: first run online and every later run offline, a secrets warning at the copy step, and wording that matches what the mechanisms actually guarantee. | 11 |

## B. Earlier proposals that add unjustified scope

| ID | Severity | Proposal challenged | Reviewer's position |
|----|----------|--------------------|---------------------|
| B1 | 🟡 | 13 per-module `pyproject.toml` files in a uv workspace | One root project. Isolation is the gate's job, not packaging's. |
| B2 | 🟡 | Consumer-owned contracts mapped by the orchestrator, and splitting M10 | A data-only contracts module is simpler and only relocates existing models. |
| B3 | 🟡 | Two type checkers plus the escape hatches around them | mypy only, with central `[[tool.mypy.overrides]]` and typed adapters. No `typings/` folder. |
| B4 | 🟡 | Redesigning M07 for institutional sign-on, or keeping it with the null resolver, loader, batching, circuit breaker and HandoffCoordinator | Defer it, or keep only the minimal shape in A2. |
| B5 | 🟡 | Splitting modules further | Each split adds surface. Fix scope and transitive imports instead. Keep 13 modules. |
| B6 | 🟡 | Overlapping download and commit through a queue of size one | Premature optimization. Keep processing serial. |
| B7 | 🟢 | WAL plus a seal step | The default journal mode, `busy_timeout` and read-only readers keep the pack to one file. |
| B8 | 🟢 | Stale-PID lock recovery and a `deferred_unlink` state | An OS file lock (`filelock`). A failed delete stops the run. |
| B9 | 🟢 | Planted-defect runs and checksum-frozen tests | The shared harness removes self-grading. The golden hash is optional. |
| B10 | 🟢 | structlog, pydantic-ai, instructor | A small JSONL writer, plus the `openai` SDK and Pydantic validation. Keep `mcp`, `filelock`, `httpx` and one named extraction library. |
| B11 | 🟢 | Cancel token, export profiles, READMEs and JSON Schema, full parsers for comment detection, Ruff `S` under the ban, log retention | Little value in v1. |
| B12 | 🟢 | Long Alternatives and Risks sections | Keep both sections as one table each. |
| N1 | 🟢 | Implementation details in the feature spec, database internals in contracts, `run_external_linters` | Move the details to tickets, remove the internals, drop the flag. |

## C. Simplest plan that meets the audit goals (reviewer's proposal)

- **Modules:** 13. Gate, launchers and harness; contracts; runtime; AI engine; planner; harvesters; dedup and ranking; downloader and staging; extraction; pack store; orchestrator and CLI; Web UI; MCP.
- **Extended access:** moved to v2.
- **Owner decisions requested:**
  1. Defer or keep M07.
  2. Drop topic relevance, or move it to the orchestrator using embeddings.
  3. Approve a v1 provider set.

Dispositions of A1-A8, B1-B12 and N1 are recorded in `goldfish_review_report.md`.
