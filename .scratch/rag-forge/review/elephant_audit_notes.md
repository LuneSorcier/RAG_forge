# Elephant Audit Notes (primary auditor, written before reading reviewer reports)

**Target:** `.scratch/rag-forge/spec.md` (lines 1-861; Detailed Implementation Plan starts at line 77)
**Method:** antagonistic read against the requester's 5-point checklist and the `codebase-design` vocabulary (module, interface, seam, adapter, depth).

Severity: 🔴 Blocker (plan cannot pass its own gate or cannot work as written), 🟡 Major (hidden coupling, missing contract, or test a non-coder cannot run), 🟢 Nit.

## A. Hidden coupling and missing dependencies

| ID | Sev | Finding | Evidence | Fix |
|----|-----|---------|----------|-----|
| E-01 | 🔴 | The dynamic `importlib` load of M07 from M08 does not remove the dependency, it hides it from the import guard. M08 must still know M07's function names and build `ExtendedResolutionRequest`. Under pyright strict, `importlib.import_module(...)` returns `ModuleType`; every attribute is Unknown, so `reportUnknownMemberType` fails, and `# type: ignore` is banned. The plan cannot pass its own gate. | M08 deps, gate rule 4, pyright block | Invert the seam. M08 (renumbered M11) owns an `ExtendedAccessPort` Protocol and its request/result types. The extended access adapter (renumbered M12) implements it and comes after. The orchestrator injects the real adapter or a `NoExtendedAccess` null adapter. Ban `importlib.import_module` and `__import__` outside M01. Contradicts ADR-0003, so ADR-0005 supersedes that part. |
| E-02 | 🟡 | M10 input `SourceCommitRecord` uses `PlannedSourceItem` (M06) and `StagedArtifactMetadata` (M08), but M10 lists only M01, M02, M03, M09. Undeclared dependencies. | M10 contract | The store owns its own input types made of plain fields. The orchestrator maps. Then the MCP server, which depends on the store, no longer rebuilds when M06, M08 or M09 change. |
| E-03 | 🟡 | M09 depends on M08 only to import `StagedArtifactMetadata`. Extraction is coupled to the downloader for one type. | M09 deps | M09 input becomes `file_path, declared_content_type, canonical_id, expected_title, topic_keywords, chunk sizes`. M09 depends on M02 only and is testable from fixture files alone. |
| E-04 | 🟡 | M05 depends on M04 only for the `SemanticResearchBrief` type. | M05 deps | Harvest input takes plain query lists per facet. |
| E-05 | 🟡 | Every module lists M01 as a runtime dependency. M01 is a dev-time gate; no module imports it. Listing it hides the real runtime graph. | All "Strict Dependencies" | "Depends On" lists runtime imports only. Every module is "gated by M01". |
| E-06 | 🟡 | `RuntimeConfig` in M02 holds LLM, embedding, extended-access and web fields. M02 must change whenever any later module needs a setting: knowledge flows backwards, and every change to M02 can break all 12 dependents. | M02 output contract | M02 exposes a generic typed section loader `load_section(name, model)`. Each module owns its settings model. Depth Profiles move to the planner as constants (the glossary fixes them at 15/40/100/250). `embedding_dimensions` is derived from the model, not configured. |
| E-07 | 🟡 | The isolation guard allows importing any earlier module, not only declared ones, and "public interface" is never defined. | Gate rule 4 | Each module has its own `pyproject.toml` (also required by `[tool.uv.workspace] members = ["modules/*"]`, and missing from the tree). The guard checks AST imports ⊆ declared workspace dependencies ⊆ earlier modules. Public surface is `mXX_pkg` and `mXX_pkg.contracts` only. |
| E-08 | 🟡 | M11 has no progress-event output, no plan-confirmation input, and no cancellation. M12 cannot stream SSE progress, cannot send the Review-Plan checklist back, and cannot relay Visible Browser Handoff. | M11/M12 contracts | M11 takes a discriminated union of commands (`Build`, `Resume`, `ConfirmPlan`, `Query`, `Inspect`, `Doctor`, `Init`), an `EventSink` callback and a `CancelToken`. M12 adapts events to SSE. Handoff is an injected `OperatorHandoff` port. |
| E-09 | 🟡 | M13 depends on M03 to embed queries. If the runtime embedding model changes, M13 queries an old pack with a different model and gets silent garbage. | M13 deps, ADR-0001 consequence | The store embeds queries itself, using the model recorded in the pack, and fails loudly on a mismatch. The MCP server depends on the store and M02 only. |
| E-10 | 🟡 | `StructuredCompletionResult.raw_json: dict[str, object]` pushes validation and retry-on-invalid-JSON to every caller. That is a shallow interface. | M03 contract | `complete(request, response_model: type[T]) -> T`: the gateway validates with pydantic and retries in one place. |
| E-11 | 🟢 | Separate "ollama" provider while the example config already uses Ollama's OpenAI-compatible `/v1` endpoint. Two adapters for one protocol. | M02 `llm_provider`, config | One OpenAI-compatible adapter plus a fake. |

## B. Oversized modules (split to stop cascading failures)

| ID | Sev | Finding | Fix |
|----|-----|---------|-----|
| E-12 | 🟡 | M03 joins two different kinds of dependency: a remote LLM (true external) and a local CPU model with a large one-time download. M10 and M13 need only embeddings, but they carry the LLM code. | Split into an LLM gateway and an embedding engine. |
| E-13 | 🔴 | M05 wraps 13 third-party APIs in one module and one ticket. One upstream change (for example Reddit) fails the whole module's `PROVIDERS_COVERED=13` test. It also cannot fit one agent context, which the spec's own Further Notes require. | Split into a harvest core (contract, polite HTTP client, per-provider failure isolation) plus 3 provider modules: scholarly, books and archives, community and web. These match the spec's own three groups. |
| E-14 | 🟡 | M12 joins a FastAPI app with OS shell launchers that sit at repo root, outside `modules/M12_*/`. This breaks folder isolation. The launchers install browsers and models that M03 and M07 need for their own acceptance tests, but M12 is built last. | Split into the Web UI and a final launcher/provisioning module. Root `run.bat` and `run.sh` become one-line shims allow-listed by M01. Each module that owns a download asset exposes its own fetch command (embedding model, OCR Latin model, Playwright browser). |
| E-15 | 🟢 | M06 (dedup and ranking) and M09 (extraction and chunking) stay merged. Each has a small interface and lots of behaviour, so they are deep modules. Splitting them would create shallow modules. Dedup and chunking stay as internal seams. | No split. |

## C. Shared mutable state

| ID | Sev | Finding | Fix |
|----|-----|---------|-----|
| E-16 | 🟡 | `knowledge-bases/<slug>/acquisition_plan.json` is written by M06, while M10 owns the rest of the pack, and M12 edits it through M11. There are two writers on one directory. | One owner per path. The store owns every write under `knowledge-bases/`. The planner is pure (it returns the plan and serializes it to and from text). |
| E-17 | 🟡 | `.staging/` is written by M08 and by M07 (`target_staging_file`). M07's Playwright download also bypasses M08's 1 GB cap and 30-minute timeout. | Only the staging module owns `.staging/`. The adapter writes only into the destination path the lease hands it, inside the lease; the staging module then checks size and hash. |
| E-18 | 🟡 | `app-runtime-logs/` gets concurrent appends from the CLI, the web server and the MCP server. No file naming rule exists. | One file per run: `app-runtime-logs/<YYYY-MM-DD>/<run_id>.jsonl`, written only through the M02 `RunLogger`, which is injected and is not a global. |
| E-19 | 🟡 | No rule bans process-global mutable state (module-level lists, dicts, singletons, `global`). | New M01 rule `NO_SHARED_MUTABLE_STATE`. It also bans the runtime folder name literals outside M02. |
| E-20 | 🟡 | The SQLite pack is read by the web UI and the MCP server while a build writes it. No WAL mode and no read-only open are specified. | The store opens readers with `mode=ro` and uses WAL. Only store code touches pack files. |

## D. Comment ban and readable code

| ID | Sev | Finding | Fix |
|----|-----|---------|-----|
| E-21 | 🔴 | Untyped third-party libraries (rapidocr, possibly fastembed, sqlite-vec, ebooklib) fail `reportMissingTypeStubs` and `reportUnknown*` under strict pyright. With no inline escape and no per-library config in `pyproject.toml`, the gate cannot pass. | Per-module `typings/` stub folders (`.pyi`, also comment-scanned). Pyright `extraPaths` and mypy `mypy_path` point at them. Add the `pydantic.mypy` plugin. |
| E-22 | 🟡 | The comment ban misses the Web UI's `.html`, `.js` and `.css` files, inline batch comments (`& REM`, `@REM`), f-string expression statements, and `.pyi` files. The `.sh` rule "any `#` outside quotes" false-fails on `$#` and `${var#x}`. | Extend the rule set. A shell `#` counts only at word start. Use a JS lexer, not a regex. |
| E-23 | 🟡 | Nothing enforces readability, which is the only thing that replaces comments: no complexity limit, no function or file length limit, no `ruff format --check`, no `INP` (implicit namespace packages). `TCH` is the deprecated alias of `TC`. | Add `C90` (max-complexity 8), pylint limits (args 5, branches 8, statements 30, returns 4), file ≤ 300 lines, function ≤ 40 lines, `ruff format --check`, `INP`, `FBT`, `S`, `BLE`, `ASYNC`. |
| E-24 | 🟡 | The gate runs no tests. "exits 0 only if every check passes" can pass with failing pytest suites. | The gate runs `pytest` for the targeted modules. |

## E. Logging layers

| ID | Sev | Finding | Fix |
|----|-----|---------|-----|
| E-25 | 🔴 | `agent-logs/` is checked only for existence. Only ticket 01 mentions writing to it. M02's `LogEventInput.stream="module_agent"` suggests runtime code writes into the source tree. | Runtime never writes `agent-logs/`. The implementing agent writes `agent-logs/<ticket>-<UTC timestamp>.md` with a fixed heading set, including `src_tree_sha256`. M01 rule `AGENT_LOG_CURRENT` fails when the latest entry's hash does not match the module's current `src/` tree. |
| E-26 | 🟡 | `app-runtime-logs/` is wired only for M02 and M11. The MCP server writing logs to stdout would corrupt JSON-RPC. | Every runtime module receives a `RunLogger`. Every acceptance command prints the log file path it wrote. The MCP server logs only to file. |

## F. Acceptance tests a non-coder cannot run or judge

| ID | Sev | Finding | Fix |
|----|-----|---------|-----|
| E-27 | 🟡 | Outputs such as "exact expected rule_id", "resolved relative paths", "count of validated items" or "ranked citations" need technical judgement. | One output convention for all modules: numbered `[PASS]`/`[FAIL]` lines in plain words (`expected X, got Y`), and a final line `MXX ACCEPTANCE: PASS (n/n checks)`. |
| E-28 | 🔴 | Tests cannot run as written: M08 byte-limit test at 1 GB, 30-minute timeout, M09 15-minute timeout (and the timeout verdict is not tested at all), M03 "--offline" on a clean machine (the model must be downloaded first), M07 Playwright browser not installed until M12. | Self-tests override limits (1 MB, 3 s, 2 s). Assets get an explicit one-time fetch command, run first. |
| E-29 | 🟡 | On Windows, a timed-out extraction thread keeps the file handle open, so the lease's unconditional delete raises `PermissionError`. A thread cannot be killed. | Extraction runs in a killable child process. The lease kills it, then deletes the file, retrying the delete with backoff. |
| E-30 | 🟡 | The Integrity Verdict omits the topic-alignment rejection that the glossary requires, and the test omits the EPUB, HTML, text, empty-stub and timeout cases. Default RapidOCR recognition is Chinese/English; Portuguese diacritics need a Latin recognition model. | Add `REJECTED_OFF_TOPIC`. Use a 7-fixture test including a scanned Portuguese page with accents. |
| E-31 | 🟡 | The M10 "atomic" claim covers several files. SQLite commits atomically, but `chunks.jsonl`, `corpus/*.md` and the manifest are separate writes. There is also no API to record rejected or skipped sources, which the Provenance Manifest must list. | SQLite is the single source of truth. The JSONL, Markdown and manifest are exports regenerated after commit by temp-file-and-rename and reconciled on open. Add `record_outcome(rejected/skipped)`. |
| E-32 | 🟡 | Web UI bound to loopback with no Host check and no token. Any website open in the operator's browser can POST to `127.0.0.1:8765`: start builds, overwrite `secrets.env` through the wizard, read packs. | Host-header allow-list, a random per-launch token for state-changing requests, and keys never echoed back. |
| E-33 | 🟡 | Missing provider credentials. CORE needs an API key, Reddit needs OAuth app credentials, Unpaywall needs a contact email, and "Web General" has no defined search backend at all. "Open, keyless" is false for at least three of the thirteen. | Provider settings section. Providers without credentials report `skipped_unconfigured`, like extended access. |
| E-34 | 🟡 | Extended-access adapter shapes (`academic_portal` keyed by DOI with `input[name='request']`; `aggregated_library` with `mirror_links`) match shadow-library mirror sites. The spec's Out of Scope forbids paywall circumvention. | ESCALATE to the operator: state that Extended Source Endpoints are portals the operator is licensed to use (institutional library or publisher sign-in), and keep the channel off by default (it already is). No capability added. |
| E-35 | 🟢 | Two different prompts can produce the same topic slug. The second build would silently resume into the first pack. | The store records the brief hash. A different brief gets a `-2` suffix. |
| E-36 | 🟢 | It is unverified that `intfloat/multilingual-e5-small` is a built-in fastembed model. The fastembed README shows an `add_custom_model` registration example for it. | The M04 (embedding) ticket verifies `TextEmbedding.list_supported_models()` and registers the model as a custom one if absent. |
