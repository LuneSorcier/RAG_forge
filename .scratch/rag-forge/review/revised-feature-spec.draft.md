> Superseded on 2026-12-08 by `../spec.md` (second revision: 33 Search Languages, R-10 and R-11 decided). Kept for history only; do not build from this file.

# RAG Forge Specification

Status: ready-for-agent. Two tickets are `needs-info` until the owner settles risk R-10: ticket 12 (M12 Extended Access Adapter) and ticket 19 (wiring it into the pipeline). The Web General part of ticket 09 is limited to "skipped as not configured" until the owner picks a search backend (R-11).

Revised on 2026-12-08 by an antagonistic architecture audit. Reports: [review/](review/). Vocabulary: [GLOSSARY.md](../../GLOSSARY.md). Decisions: [docs/adr/](../../docs/adr/).

## Problem Statement

A non-coding operator who wants a citation-backed retrieval database (RAG: retrieval-augmented generation) for a research topic faces four obstacles:

1. Relevant material is scattered across academic, library and web sources, so finding it means manual triage.
2. Full documents take a lot of disk space. Some downloads turn out to be broken files or error pages, and scanned PDFs contain no extractable text.
3. Results stored inside a cloud service or a database server cannot be moved between computers or uploaded to tools such as NotebookLM, Claude Projects, Custom GPTs, AnythingLLM or Open WebUI.
4. Large single-file scripts break when a person or an AI coding agent edits them.

## Solution

RAG Forge is a portable Python application managed by `uv`. It turns a natural-language prompt into a **Knowledge Pack**: one folder holding a **Hybrid Retrieval** index (SQLite FTS5 + sqlite-vec), a Markdown corpus and a **Provenance Manifest**.

1. The operator double-clicks a launcher, picks **Full-Auto Mode** (default) or **Review-Plan Mode**, and picks a **Depth Profile**.
2. The app plans searches, harvests **Primary Open Sources** and ranks the results.
3. It downloads one source at a time into a single staging slot held by a **Staged Artifact Lease**.
4. It checks each file with an **Integrity Verdict**, extracts its text (with OCR for scanned pages), saves it to the Knowledge Pack, and deletes the raw file.
5. Operators with authorized portal access can add an optional, separately configured **Extended Source Endpoint** adapter.

The code is split into 18 small modules. Each module has its own folder, declares its imports, contains no comments, is strictly type-checked, and ships one acceptance command whose last line reads `PASS` or `FAIL`. The application offers three surfaces: a command-line interface, a local web page, and a local MCP server for AI assistants.

## User Stories

1. As a non-coding operator, I want to copy the RAG Forge folder to a Windows 10+ (x86-64), macOS 12+ or Linux (x86-64 or arm64, glibc) computer and double-click a launcher, so that `uv`, Python, dependencies, models and browser binaries install into the folder itself. The first launch needs internet access; nothing has to be installed by hand.
2. As a non-coding operator, I want a guided first-run setup page to choose an OpenAI-compatible cloud LLM (Gemini, OpenAI, OpenRouter) or local Ollama, so that I can configure the AI engine without editing files.
3. As a non-coding operator, I want embeddings computed on my CPU with a multilingual model, so that embedding needs no GPU, has no API charge, and works for English, Portuguese and Spanish.
4. As a non-coding operator, I want to enter one research prompt and click Build in **Full-Auto Mode**, so that I receive a finished **Knowledge Pack** without managing intermediate steps.
5. As a non-coding operator, I want to pick a **Depth Profile** (`Quick` 15, `Standard` 40, `Deep` 100, `Mariana Deep` 250), so that the pack targets that number of saved sources. Ranked reserve sources replace rejected ones, and any shortfall is reported.
6. As a non-coding operator, I want **Review-Plan Mode** in both the web page and the command line, so that the build pauses after ranking and I can uncheck sources before any download starts.
7. As a researcher, I want my prompt turned into a **Semantic Research Brief** with a topic name, sub-questions, multilingual searches and inclusion criteria, so that discovery covers terminology beyond my exact wording.
8. As a researcher, I want thirteen **Primary Open Sources** searched (OpenAlex, Crossref, Semantic Scholar, Unpaywall, CORE, DOAJ, PubMed, arXiv, Open Library, Internet Archive, Stack Exchange, Reddit, Web General), so that open literature, books and technical discussions are found automatically. Sources that need a key or account are skipped and reported until I configure them.
9. As a researcher, I want **Discovered Candidates** that share any identifier (DOI, arXiv ID, ISBN or normalized URL) merged before download, so that the same work downloads at most once.
10. As a researcher, I want sources ranked by embedding similarity and, when the LLM is available, LLM relevance scoring against my brief, so that the most relevant sources use my budget first.
11. As an operator with licensed access to an institutional or publisher portal, I want to configure optional **Extended Source Endpoints** in git-ignored files, with no domains in the code, so that sources my licence covers but open sources lack can still be retrieved.
12. As an operator who leaves **Extended Source Endpoints** unconfigured, I want the adapter to report `skipped_unconfigured` without an error, so that builds succeed with **Primary Open Sources** alone.
13. As an operator using **Extended Source Endpoints**, I want a health check at build start that warns me when an endpoint answers HTTP 404 or 503 and switches to my configured backup addresses, so that an expired endpoint never stops a build.
14. As an operator using **Extended Source Endpoints**, I want DOM selectors kept in a versioned **Selector Manifest** with a git-ignored local override, so that a selector change needs no code edit.
15. As an operator using **Extended Source Endpoints**, I want **Visible Browser Handoff** when a portal shows a sign-in or human check. In Full-Auto Mode the build never waits: those sources are deferred and listed in the summary, and a later `resume` in Review-Plan Mode retries them with the prompt. That way the rest of the build is never blocked.
16. As an operator on a laptop with limited disk space, I want at most one raw downloaded file on disk at any moment. The file is deleted when its work step ends, or at the next start after a hard crash.
17. As an operator running long builds, I want per-source limits (1 GB download size, 30-minute download timeout, 15-minute extraction timeout, 3 attempts). I also want an endpoint that fails 3 times in a row skipped for the rest of the run, so that one bad file or portal cannot hang a run.
18. As an operator with scanned PDFs, I want OCR to run automatically when a page has no embedded text, including Portuguese and Spanish accents, without installing system programs.
19. As a researcher, I want an **Integrity Verdict** that checks file signature, completeness, size and readable text density, plus a topic check that compares the meaning of each text with my brief using the multilingual embedding model. That way error pages, corrupt or truncated downloads, oversized archives, empty stubs and off-topic files never enter the pack, whatever language they are in.
20. As an operator whose laptop sleeps or crashes mid-build, I want `resume` to remove any leftover staged file, skip saved sources, and finish the rest without duplicates.
21. As an AI power user, I want each **Knowledge Pack** to contain one Markdown file per source (with title, authors, source link and licence at the top), a chunk ledger and a **Provenance Manifest**, so that I can upload the corpus to tools that accept Markdown. Their file-count limits still apply.
22. As an AI power user, I want each **Knowledge Pack** to contain a single-file **Hybrid Retrieval** index that combines keyword ranking (BM25) and vector similarity by Reciprocal Rank Fusion, so that I can query offline.
23. As a local AI user (Claude Desktop, Cursor, Antigravity), I want a read-only MCP server with a printed client configuration snippet, so that my assistant can list packs, search them, read sources and read manifests.
24. As a non-coding operator, I want a local web page that shows live progress, the number of raw files on disk, and a search box, so that I can monitor builds and test retrieval without a terminal.
25. As a non-coding operator supervising AI coding agents, I want to type `run.bat verify MNN` and read one final line (`MNN ACCEPTANCE: PASS (n/n checks)`), so that I can accept each module without reading code.
26. As a security-conscious operator, I want API keys kept out of git, redacted from every log line and Provenance Manifest, and left out of copies made with `run.bat clean-copy`, so that sharing the project or a pack does not leak credentials.

## Proposed Architecture

Build order equals module number. A module imports only lower-numbered modules that it declares. M01 checks every module and is imported by none.

| ID | Module | Responsibility | Depends On | Ticket |
|----|--------|----------------|------------|--------|
| M01 | Quality Gate and Workspace Guard | Launchers, portable bootstrap, verb dispatch, module scaffold, every gate rule, the `verify` judge, `clean-copy` | none | [01](issues/01-quality-gate-and-workspace-guard.md) |
| M02 | Runtime Config and Observability | `RuntimeContext`: paths, config sections, secrets, redaction, run logger, vocabulary | none | [02](issues/02-runtime-config-and-observability.md) |
| M03 | LLM Gateway | Typed structured answers from OpenAI-compatible endpoints | M02 | [03](issues/03-llm-gateway.md) |
| M04 | Embedding Engine | Local CPU embeddings and token counting | M02 | [04](issues/04-embedding-engine.md) |
| M05 | Semantic Query Planner | Prompt to Semantic Research Brief | M02, M03 | [05](issues/05-semantic-query-planner.md) |
| M06 | Harvest Core | Provider seam, Discovered Candidate, polite HTTP | M02 | [06](issues/06-harvest-core.md) |
| M07 | Scholarly Harvesters | OpenAlex, Crossref, Semantic Scholar, CORE, DOAJ, PubMed, arXiv, Unpaywall | M02, M06 | [07](issues/07-scholarly-harvesters.md) |
| M08 | Book and Archive Harvesters | Open Library, Internet Archive | M02, M06 | [08](issues/08-book-archive-harvesters.md) |
| M09 | Community and Web Harvesters | Stack Exchange, Reddit, Web General | M02, M06 | [09](issues/09-community-web-harvesters.md) |
| M10 | Dedup and Acquisition Planner | Canonical identity, ranking, budget plus reserves | M02, M03, M04, M05, M06 | [10](issues/10-dedup-and-acquisition-planner.md) |
| M11 | Staging Guard and Downloader | Staging slot, lock, bounded download, Extended Access port | M02 | [11](issues/11-staging-guard-and-downloader.md) |
| M12 | Extended Access Adapter (optional) | Configured portals, health checks, handoff | M02, M11 | [12](issues/12-extended-access-adapter.md) |
| M13 | Content Extractor, OCR and Chunker | Integrity Verdict, Markdown, OCR, chunks (child process) | M02 | [13](issues/13-content-extractor-ocr-and-chunker.md) |
| M14 | Knowledge Pack Store | SQLite truth, exports, Hybrid Retrieval, reader and writer | M02, M04 | [14](issues/14-knowledge-pack-store.md) |
| M15 | Pipeline Orchestrator | Composition root: builds, topic check, resume, events, demo kit, setup, doctor | M02-M11, M13, M14 (M12 through ticket 19) | [15](issues/15-pipeline-orchestrator.md) |
| M16 | Headless CLI | `rag-forge` commands | M02, M15 | [16](issues/16-headless-cli.md) |
| M17 | Local Web UI | FastAPI + static page, SSE, wizard, review, search | M02, M15 | [17](issues/17-local-web-ui.md) |
| M18 | Local MCP Query Server | Read-only stdio MCP over M14 | M02, M14 | [18](issues/18-local-mcp-query-server.md) |
| (19) | Extended access wiring | M15 declares M12 once R-10 is settled | M12, M15 | [19](issues/19-extended-access-wiring.md) |

```text
prompt ─► M05 plan ─► M06 harvest (M07, M08, M09 providers) ─► M10 dedup + rank ─► [Review-Plan pause]
        ─► for each planned source, one at a time:
             M11 lease opens ─► download (open links, else a link found by M12) ─► M13 verdict + extract
             ─► M15 topic check ─► M14 commit (or record outcome) ─► lease closes, raw file deleted
        ─► M14 seal ─► Knowledge Pack
M16 CLI and M17 Web UI drive M15. M18 MCP reads M14 directly.
```

## Implementation Decisions

- **Small modules, declared imports.** Each module folder holds its own `pyproject.toml` that declares every import. M01 fails undeclared imports, imports of higher-numbered modules, imports of private submodules, and any dynamic import.
- **Light contracts and one composition root.**
  - Each module publishes its types in a `contracts` submodule that may import only the standard library, pydantic and other modules' contracts, so importing a type never loads OCR, browsers or models.
  - A module uses another module's types only when it declares that module.
  - At the volatile seams (staging targets, pack commit records, the types M16 and M17 see), the consuming module owns the type and M15 converts. A change inside M13 can therefore break M15's mapping but no other module.
  - Only stable glossary vocabulary is shared (in M02).
- **Seams with two adapters.** The LLM, embeddings, every provider, browser automation and the Extended Access port each have a production adapter and a test adapter. Extended access is a port owned by M11, implemented by M12, and injected by M15 (a null adapter when disabled). Nothing is loaded by name at runtime ([ADR-0005](../../docs/adr/0005-consumer-owned-extended-access-port.md), superseding the dynamic-import part of ADR-0003).
- **No shared mutable state.** One writer per path (table in the Detailed Implementation Plan). No module-level mutable globals. Run identity, paths, logger and cancellation travel in a frozen `RuntimeContext`.
- **Zero comments, readable code.** Comments and docstrings are banned in Python, stubs, config, scripts and web assets, detected by language-aware parsers. Readability is enforced instead by limits: complexity ≤ 8, ≤ 5 arguments, functions ≤ 40 lines, files ≤ 300 lines, formatter check, naming rules. Intent goes in names, types, `Field(description=...)`, GLOSSARY.md, ADRs and agent logs. Untyped libraries get local `.pyi` stubs. There is one type checker: mypy strict.
- **Dual Logging.** Runtime events go to `app-runtime-logs/<date>/<run_id>.jsonl` through the injected `RunLogger`. Coding agents write `modules/MNN_*/agent-logs/` entries that M01 checks against the module's current source hash. Runtime code never writes agent logs.
- **SQLite is the source of truth.**
  - Each source commits in one transaction.
  - The Markdown corpus, chunk ledger, plan and manifest are exports that only the writer regenerates.
  - SQLite's default journal and a busy timeout keep the pack to one file. Readers open it read-only.
- **Killable extraction.** Extraction runs in a child process killed at its deadline, so timeouts are real and the raw file can always be deleted afterwards (Windows locks files that are open).
- **Launchers first.** M01 owns `run.bat`, `run.sh` and `run.command`, and dispatches their verbs in Python.
  - From the first module on, a non-coder runs `run.bat verify MNN`.
  - `run.bat verify all` re-runs every earlier module, so a change that breaks an earlier module shows at once.

## Alternatives Considered

| Decision | Chosen | Rejected and why |
|----------|--------|------------------|
| Extended access seam | Port owned by M11, adapter injected by M15 | `importlib` load by config string: under strict typing it yields untyped objects with no allowed escape, it hides the dependency from the import check, and it lets config choose code to execute. |
| Contract location | Light per-module `contracts` submodules, consumer-owned types at volatile seams, vocabulary in M02 | One shared, data-only contracts module (proposed by the Stage 8 review): simpler to find, but every field change would touch a module all 18 depend on, which is the cascade the audit is meant to stop. Unrestricted producer-owned types: the original design, which created undeclared transitive dependencies (M18 pulling in OCR and downloader code). |
| Packaging | uv workspace, one `pyproject.toml` per module, versions pinned once in root constraints | One root project (Stage 8 proposal): fewer files, but every module's dependency list would live in one shared file that every agent edits. |
| Module count | 18 small modules | 13 modules: M03 mixed remote and local dependency types; M05 held 13 third-party APIs in one ticket; M12 mixed a web server with OS launchers. Splitting M13 extraction from chunking, or M14 writer from reader, was rejected because no downstream module gains from it, so the split would only make two shallower modules. |
| Download concurrency | Strictly one source at a time | Pipelining the next download during the current commit: still meets the one-raw-file rule, but adds ordering logic and interleaved events for a gain of seconds per source. Revisit if throughput becomes a problem. |
| Ranking | Embedding shortlist, then batched LLM scoring; embedding-only fallback | LLM scoring of every candidate: unbounded cost on CPU models. Embedding-only by default: weaker relevance for short abstracts. A cross-encoder: one more local model to download. |
| Type checking | mypy strict only | mypy + Pyright: two strict checkers with no suppression leave agents stuck where they disagree, and Pyright adds a Node.js runtime to the portable folder. |
| Store atomicity | SQLite truth plus regenerated exports | Atomic multi-file commit: impossible across SQLite and filesystem renames. LanceDB: rejected in ADR-0001. |
| Journal mode | SQLite default journal with `busy_timeout`; read-only readers | WAL plus a seal step: adds side files and a lifecycle step for little gain, because each commit is short. |
| Build lock | `filelock` OS lock, released when the process dies | PID files with stale-process recovery: PIDs get reused, and the OS lock already covers crashes. |
| Topic check | Embedding similarity in M15, multilingual | Keyword match in M13: misfires when the brief and the source use different languages. |
| Extended access result | M12 returns a link and session headers; M11 downloads | M12 writes the file: a second writer to `.staging/` and a second set of size and time limits. |
| Runtime packaging | uv bootstrap into `.runtime/` | Frozen bundle (PyInstaller): a per-OS build pipeline and large binaries, and module-by-module verification no longer works. |
| Live progress transport | Server-Sent Events | WebSocket: two-way traffic is not needed; operator actions are plain POST requests. |
| Retrieval fusion | Reciprocal Rank Fusion (one constant, k = 60) | Weighted score fusion: BM25 and cosine scores are on different scales and need tuning per pack. |

## Testing Decisions

- **Interface-only tests.** Tests exercise each module through its public surface, so refactors that keep behaviour need no test changes.
- **Stand-ins by dependency type:**
  - Pure logic (M05 slug and repair, M10 dedup and ranking, M13 chunking) uses deterministic inputs.
  - Files and SQLite (M02, M11, M14, M15, M18) use temporary folders and real SQLite, never mocks.
  - External services (M03, M06-M09, M12) use fake adapters, local loopback servers and committed recordings.
  - The Web UI (M17) is tested through its HTTP/SSE API against a loopback server, plus a 5-step manual checklist.
- **Offline after provisioning.** `run.bat m04 fetch-model`, `run.bat m13 fetch-ocr-models` and `run.bat m12 install-browser` (or `run.bat provision` once M15 exists) download once into `.runtime/`. After that, every acceptance run needs no network.
- **External judge.** Each ticket fixes its list of check sentences before coding. That list is committed as `tests/acceptance.golden.txt`, and the ticket records its SHA-256. `rag-forge-gate accept MNN` then:
  - fails if the golden file changed;
  - runs the module's self-test in a temporary folder that shares the real model cache;
  - runs `tests/`;
  - watches the temporary `.staging/` folder itself;
  - adds its own standard checks;
  - copies the run log back;
  - prints the verdict.
- **Negative checks are mandatory.** Every acceptance list includes at least one planted fault (an HTTP 429, an oversized file, a corrupt PDF, a killed process) whose expected outcome is a specific refusal message.
- **Live smoke tests (opt-in).** `rag-forge-m0N record-fixtures` and `rag-forge-m03 ping` touch real services. They print `PASS` or `DEGRADED` and are never part of `verify`.
- **Cross-OS check.** M01 and M17 tickets include a launcher checklist for Windows, macOS and Linux.

## Risks and Mitigations

| ID | Risk | Impact | Mitigation | Owner |
|----|------|--------|------------|-------|
| R-01 | A crash between the SQLite commit and the export files | Corpus and index disagree | SQLite is the truth; the writer regenerates the exports after each commit and on seal | M14 |
| R-02 | Raw file cannot be deleted (Windows handle, antivirus) | A second raw file on disk | Extraction in a killable child process; delete retried for 2 s, then the build stops with a message naming the file, and the next start sweeps it | M11, M13 |
| R-03 | Worst-case Mariana Deep run (250 sources × 105 min) | Days-long runs | Per-source limits, endpoints skipped after 3 failures, Full-Auto never waits for a human, cancel button, progress events | M11, M12, M15 |
| R-04 | LLM unavailable, slow or costly | Planning or ranking stalls | Deterministic fallback brief; embedding shortlist (budget × 3) before batched scoring; `embedding_only` fallback shown to the operator | M05, M10 |
| R-05 | A website in the operator's browser calls the local web server (CSRF, DNS rebinding) | Builds started, secrets overwritten | Bind 127.0.0.1; Host allow-list; per-launch token for every state-changing request; keys never echoed | M17 |
| R-06 | Untrusted metadata URLs point at loopback or LAN addresses (SSRF) | Requests to Ollama, the UI or LAN devices | Downloader refuses loopback, private and link-local destinations outside self-tests | M11 |
| R-07 | Malicious or huge documents (decompression bombs, parser bugs) | Crash or memory exhaustion | Child process with a time limit, page cap and maximum decompressed EPUB size | M13 |
| R-08 | Harvested text contains instructions (prompt injection) | Manipulated ranking or assistant behaviour | Untrusted text fenced and labelled in LLM prompts; scores clamped to 0-1; MCP results flagged `untrusted_content` | M10, M18 |
| R-09 | Shared packs leak operator data | Endpoint domains, URL tokens, usernames exposed | Allow-listed manifest fields; query strings stripped; extended access recorded as a channel name only; relative paths only; a redaction check on the manifest | M14 |
| R-10 | Extended access used against portals the operator is not licensed for (the shipped selectors and the "mirror" wording fit shadow-library mirrors) | Legal and compliance exposure; conflicts with Out of Scope | Off by default. **Escalated to the owner:** confirm that Extended Source Endpoints are limited to licensed institutional or publisher portals and reword the selectors and glossary accordingly, or remove M12 from v1. Ticket 12 stays `needs-info` until then. | owner |
| R-11 | Web General has no defined backend; CORE, Reddit and Unpaywall need keys, accounts or a contact email | Fewer sources than promised | `skipped_unconfigured` per provider; credential fields in config. **Escalated:** owner chooses a Web General backend (for example a self-hosted SearXNG URL) or drops it. | M07, M09, owner |
| R-12 | The chosen embedding model is not built into fastembed; OCR default models are Chinese/English only | Acceptance checks cannot pass | M04 verifies `list_supported_models()` and registers a custom model if needed; M13 downloads a Latin recognition model and tests Portuguese accents | M04, M13 |
| R-13 | Copying the folder copies `config/secrets.env` | Keys handed to another person | `run.bat clean-copy <destination>` copies only files git would track, so secrets, operator endpoint files, caches, logs and packs stay behind | M01 |
| R-14 | A copied or moved `.runtime/` | Launch failure (venvs store absolute paths) | `.runtime/platform.txt` records OS, architecture and the absolute app path; any change re-creates the virtual environment | M01 |
| R-15 | Target tools cap uploaded file counts (for example Custom GPTs, NotebookLM) | A 250-file corpus cannot be uploaded whole | Stated in story 21; merged export bundles are out of scope for v1 | owner |
| R-16 | AGPL libraries (PyMuPDF, ebooklib) enter the dependency tree | Licence obligations on a shared app | M13's libraries are fixed in the plan (pypdfium2, selectolax, markdownify, zipfile); M01's declared-dependency check makes additions visible | M13 |
| R-17 | sqlite-vec has no wheel for the operator's platform (for example Windows on ARM), or extension loading is disabled | No vector search | Supported platforms stated; `doctor` checks extension loading; readers fall back to keyword search; writers refuse with a clear message | M14, M15 |
| R-18 | OCR on minimal Linux lacks the system library `libGL` | OCR fails | `doctor` reports it with the install command | M13, M15 |
| R-19 | Root config files edited by many agents | Merge conflicts and silent rule drift | Per-file ignores and version pins are fixed by ticket 01; later changes need their own ticket; `LOCK_DRIFT` gate rule | M01 |

## Out of Scope

- Hardcoded endpoint domains or mirror lists in code; paywall-circumvention logic; anti-bot or fingerprint-evasion libraries (`playwright-stealth`); automated CAPTCHA solving.
- Multi-user or remote deployment, authentication systems, cloud vector databases, Docker.
- Parallel raw downloads and concurrent builds (one build at a time per folder).
- Audio/video transcription; scraping behind private social-media logins; live-internet tests inside `verify`.
- Incremental refresh of an existing pack, removing sources from a pack, merging packs, merged export bundles, an air-gapped first run, UI translations.
- Windows on ARM and musl-based Linux (no sqlite-vec wheels).

## Further Notes

- Domain vocabulary: [GLOSSARY.md](../../GLOSSARY.md). Decisions: [ADR-0001](../../docs/adr/0001-sqlite-fts5-vec-rapidocr-and-relative-runtime.md), [ADR-0002](../../docs/adr/0002-zero-comments-and-strict-module-isolation.md), [ADR-0003](../../docs/adr/0003-decoupled-user-configured-extended-access-plugin.md) (dynamic-import part superseded), [ADR-0004](../../docs/adr/0004-fastapi-sse-local-ui-and-stdio-mcp-surface.md), [ADR-0005](../../docs/adr/0005-consumer-owned-extended-access-port.md).
- Tickets 01-18 map one-to-one to modules, and ticket 19 wires M12 into M15 ([issues/](issues/)). Each ticket ends with its golden acceptance list, a passing `run.bat verify MNN`, and a current agent-log entry.
- The pre-audit spec and tickets are preserved in [review/](review/) for comparison.
