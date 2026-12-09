# RAG Forge Specification

Status: ready-for-agent. All 19 tickets are ready. On 2026-12-08 the owner settled risk R-10 (M12 stays in v1 as an optional, pattern-agnostic extended access layer), settled risk R-11 (free web-search services only, plus web-page extraction) and asked for search in 33 languages. The owner also settled R-23: the keyless `ddgs` search is kept and enabled by default.

Revised on 2026-12-08 by an antagonistic architecture audit, then revised again the same day for the owner's multilingual, R-10 and R-11 decisions. Reports: [review/](review/). Vocabulary: [GLOSSARY.md](../../GLOSSARY.md). Decisions: [docs/adr/](../../docs/adr/).

## Problem Statement

A non-coding operator who wants a citation-backed retrieval database (RAG: retrieval-augmented generation) for a research topic faces four obstacles:

1. Relevant material is scattered across academic, library and web sources, so finding it means manual triage.
2. Full documents take a lot of disk space. Some downloads turn out to be broken files or error pages, and scanned PDFs contain no extractable text.
3. Results stored inside a cloud service or a database server cannot be moved between computers or uploaded to tools such as NotebookLM, Claude Projects, Custom GPTs, AnythingLLM or Open WebUI.
4. Large single-file scripts break when a person or an AI coding agent edits them.

## Solution

RAG Forge is a portable Python application managed by `uv`. It turns a natural-language prompt into a **Knowledge Pack**: one folder holding a **Hybrid Retrieval** index (SQLite FTS5 + sqlite-vec), a Markdown corpus and a **Provenance Manifest**.

1. The operator double-clicks a launcher, picks **Full-Auto Mode** (default) or **Review-Plan Mode**, and picks a **Depth Profile**.
2. The app plans searches in up to 33 languages, harvests **Primary Open Sources** (scholarly indexes, book archives, community sites, Wikipedia and free web search) and ranks the results.
3. It downloads one source at a time into a single staging slot held by a **Staged Artifact Lease**.
4. It checks each file with an **Integrity Verdict**, extracts its text (the main content of web pages, OCR for scanned pages), saves it to the Knowledge Pack, and deletes the raw file.
5. Operators can add optional, separately configured **Extended Source Endpoints**: portals or mirrors they define with YAML selectors. With none configured, that layer stays fully inactive.

The code is split into 18 small modules. Each module has its own folder, declares its imports, contains no comments, is strictly type-checked, and ships one acceptance command whose last line reads `PASS` or `FAIL`. The application offers three surfaces: a command-line interface, a local web page, and a local MCP server for AI assistants.

## User Stories

1. As a non-coding operator, I want to copy the RAG Forge folder to a Windows 10+ (x86-64), macOS 12+ or Linux (x86-64 or arm64, glibc) computer and double-click a launcher, so that `uv`, Python, dependencies, models and browser binaries install into the folder itself. The first launch needs internet access; nothing has to be installed by hand.
2. As a non-coding operator, I want a guided first-run setup page to choose an OpenAI-compatible cloud LLM (Gemini, OpenAI, OpenRouter) or local Ollama, so that I can configure the AI engine without editing files.
3. As a non-coding operator, I want embeddings computed on my CPU with a multilingual model, so that embedding needs no GPU, has no API charge, and works across the 33 search languages (English, Mandarin, Russian, German, French, Spanish, Portuguese, Hindi, Bengali, Arabic, Japanese, Korean, Polish, Turkish, Greek, Italian, Dutch, Latin, Urdu, Tamil, Marathi, Indonesian, Vietnamese, Thai, Tagalog, Swahili, Yoruba, Amharic, Hausa, Ukrainian, Romanian, Hungarian, Uzbek), with a text in one language matching a question in another.
4. As a non-coding operator, I want to enter one research prompt and click Build in **Full-Auto Mode**, so that I receive a finished **Knowledge Pack** without managing intermediate steps.
5. As a non-coding operator, I want to pick a **Depth Profile** (`Quick` 15, `Standard` 40, `Deep` 100, `Mariana Deep` 250), so that the pack targets that number of saved sources. Ranked reserve sources replace rejected ones, and any shortfall is reported.
6. As a non-coding operator, I want **Review-Plan Mode** in both the web page and the command line, so that the build pauses after ranking and I can uncheck sources before any download starts.
7. As a researcher, I want my prompt turned into a **Semantic Research Brief** with a topic name, sub-questions, inclusion criteria and searches written natively in each chosen **Search Language**, so that discovery reaches works that exist only in their authors' language. The Depth Profile sets how many languages one build searches (Quick 6, Standard 12, Deep 20, Mariana Deep all 33); English and the prompt's language are always included.
8. As a researcher, I want fourteen **Primary Open Sources** searched (OpenAlex, Crossref, Semantic Scholar, Unpaywall, CORE, DOAJ, PubMed, arXiv, Open Library, Internet Archive, Stack Exchange, Reddit, Wikipedia in every Search Language, and Web Search), so that open literature, books, encyclopedia articles, web pages and technical discussions are found automatically. Sources that need a key or account are skipped and reported until I configure them.
9. As a researcher, I want **Discovered Candidates** that share any identifier (DOI, arXiv ID, ISBN or normalized URL) merged before download, so that the same work downloads at most once.
10. As a researcher, I want sources ranked by embedding similarity and, when the LLM is available, LLM relevance scoring against my brief, so that the most relevant sources use my budget first.
11. As an operator with access to portals or mirrors that open sources lack, I want to configure optional **Extended Source Endpoints** in git-ignored files, with no domains in the code. Any page pattern (a DOI portal, a search-driven index, a login-gated repository) is described by YAML selectors, so adding a pattern needs no code change.
12. As an operator who leaves **Extended Source Endpoints** unconfigured, I want the adapter to report `skipped_unconfigured` without an error, so that builds succeed with **Primary Open Sources** alone.
13. As an operator using **Extended Source Endpoints**, I want a health check at build start that warns me when an endpoint answers HTTP 404 or 503 and switches to my configured backup addresses, so that an expired endpoint never stops a build.
14. As an operator using **Extended Source Endpoints**, I want DOM selectors kept in a versioned **Selector Manifest** with a git-ignored local override, so that a selector change needs no code edit.
15. As an operator using **Extended Source Endpoints**, I want **Visible Browser Handoff** when a portal shows a sign-in or human check. In Full-Auto Mode the build never waits: those sources are deferred and listed in the summary, and a later `resume` in Review-Plan Mode retries them with the prompt. That way the rest of the build is never blocked.
16. As an operator on a laptop with limited disk space, I want at most one raw downloaded file on disk at any moment. The file is deleted when its work step ends, or at the next start after a hard crash.
17. As an operator running long builds, I want per-source limits (1 GB download size, 30-minute download timeout, 15-minute extraction timeout, 3 attempts). I also want an endpoint that fails 3 times in a row skipped for the rest of the run, so that one bad file or portal cannot hang a run.
18. As an operator with scanned PDFs, I want OCR to run automatically when a page has no embedded text, with a recognition model matched to the source's writing system (Latin, Cyrillic, Greek, Arabic, Devanagari, Tamil, Thai, Chinese, Japanese, Korean), without installing system programs. A writing system with no available model is reported, never silently dropped.
19. As a researcher, I want an **Integrity Verdict** that checks file signature, completeness, size and readable text density, plus a topic check that compares the meaning of each text with my brief using the multilingual embedding model. That way error pages, corrupt or truncated downloads, oversized archives, empty stubs and off-topic files never enter the pack, whatever language they are in.
20. As an operator whose laptop sleeps or crashes mid-build, I want `resume` to remove any leftover staged file, skip saved sources, and finish the rest without duplicates.
21. As an AI power user, I want each **Knowledge Pack** to contain one Markdown file per source (with title, authors, source link and licence at the top), a chunk ledger and a **Provenance Manifest**, so that I can upload the corpus to tools that accept Markdown. Their file-count limits still apply.
22. As an AI power user, I want each **Knowledge Pack** to contain a single-file **Hybrid Retrieval** index that combines keyword ranking (BM25) and vector similarity by Reciprocal Rank Fusion, so that I can query offline.
23. As a local AI user (Claude Desktop, Cursor, Antigravity), I want a read-only MCP server with a printed client configuration snippet, so that my assistant can list packs, search them, read sources and read manifests.
24. As a non-coding operator, I want a local web page that shows live progress, the number of raw files on disk, and a search box, so that I can monitor builds and test retrieval without a terminal.
25. As a non-coding operator supervising AI coding agents, I want to type `run.bat verify MNN` and read one final line (`MNN ACCEPTANCE: PASS (n/n checks)`), so that I can accept each module without reading code.
26. As a security-conscious operator, I want API keys kept out of git, redacted from every log line and Provenance Manifest, and left out of copies made with `run.bat clean-copy`, so that sharing the project or a pack does not leak credentials.
27. As a researcher who cannot pay for search APIs, I want Web Search to use only free services: the keyless `ddgs` metasearch library out of the box, plus the free tiers of Tavily or Exa (no payment card) or my own SearXNG server when I configure them. A service that runs out of free quota is skipped for the rest of the build and the next one is used.
28. As a researcher, I want ordinary web pages found by Web Search saved as sources, with their main text extracted (no menus, adverts or scripts), and the document files they link to (PDF, EPUB, text) listed at the top of the source's corpus file. Searches also include a document variant (`filetype:pdf`), so that search engines return files embedded in pages directly as candidates.

## Proposed Architecture

Build order equals module number. A module imports only lower-numbered modules that it declares. M01 checks every module and is imported by none. There are **18 code modules (`M01`–`M18`)** and **19 tickets**: tickets 01–18 build the 18 modules, and follow-up ticket 19 wires `M12` into `M15`.

| ID | Module | Responsibility | Depends On | Ticket |
|----|--------|----------------|------------|--------|
| M01 | Quality Gate and Workspace Guard | Launchers, portable bootstrap, verb dispatch, module scaffold, every gate rule, the `verify` judge, `clean-copy` | none | [01](issues/01-quality-gate-and-workspace-guard.md) |
| M02 | Runtime Config and Observability | `RuntimeContext`: paths, config sections, secrets, redaction, run logger, vocabulary, languages and writing systems | none | [02](issues/02-runtime-config-and-observability.md) |
| M03 | LLM Gateway | Typed structured answers from OpenAI-compatible endpoints | M02 | [03](issues/03-llm-gateway.md) |
| M04 | Embedding Engine | Local CPU embeddings and token counting | M02 | [04](issues/04-embedding-engine.md) |
| M05 | Semantic Query Planner | Prompt to multilingual Semantic Research Brief | M02, M03 | [05](issues/05-semantic-query-planner.md) |
| M06 | Harvest Core | Provider seam, Discovered Candidate, polite HTTP | M02 | [06](issues/06-harvest-core.md) |
| M07 | Scholarly Harvesters | OpenAlex, Crossref, Semantic Scholar, CORE, DOAJ, PubMed, arXiv, Unpaywall | M02, M06 | [07](issues/07-scholarly-harvesters.md) |
| M08 | Book and Archive Harvesters | Open Library, Internet Archive | M02, M06 | [08](issues/08-book-archive-harvesters.md) |
| M09 | Community and Web Harvesters | Stack Exchange, Reddit, Wikipedia, Web Search (free backends) | M02, M06 | [09](issues/09-community-web-harvesters.md) |
| M10 | Dedup and Acquisition Planner | Canonical identity, ranking, budget plus reserves | M02, M03, M04, M05, M06 | [10](issues/10-dedup-and-acquisition-planner.md) |
| M11 | Staging Guard and Downloader | Staging slot, lock, bounded download, Extended Access port | M02 | [11](issues/11-staging-guard-and-downloader.md) |
| M12 | Extended Access Adapter (optional) | Operator-defined endpoints, selector-driven steps, health checks, handoff | M02, M11 | [12](issues/12-extended-access-adapter.md) |
| M13 | Content Extractor, OCR and Chunker | Integrity Verdict, Markdown, web main content, per-script OCR, chunks (child process) | M02 | [13](issues/13-content-extractor-ocr-and-chunker.md) |
| M14 | Knowledge Pack Store | SQLite truth, exports, Hybrid Retrieval, reader and writer | M02, M04 | [14](issues/14-knowledge-pack-store.md) |
| M15 | Pipeline Orchestrator | Composition root: builds, topic check, resume, events, demo kit, setup, doctor | M02-M11, M13, M14 (M12 through ticket 19) | [15](issues/15-pipeline-orchestrator.md) |
| M16 | Headless CLI | `rag-forge` commands | M02, M15 | [16](issues/16-headless-cli.md) |
| M17 | Local Web UI | FastAPI + static page, SSE, wizard, review, search | M02, M15 | [17](issues/17-local-web-ui.md) |
| M18 | Local MCP Query Server | Read-only stdio MCP over M14 | M02, M14 | [18](issues/18-local-mcp-query-server.md) |
| (19) | Extended access wiring | M15 declares M12 and injects it when endpoints are configured | M12, M15 | [19](issues/19-extended-access-wiring.md) |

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
- **Seams with two adapters.** The LLM, embeddings, every provider, every web-search backend, browser automation and the Extended Access port each have a production adapter and a test adapter. Extended access is a port owned by M11, implemented by M12, and injected by M15 (a null adapter when disabled). Nothing is loaded by name at runtime ([ADR-0005](../../docs/adr/0005-consumer-owned-extended-access-port.md), superseding the dynamic-import part of ADR-0003).
- **Multilingual by design.** M02 owns the 33 language codes and their writing systems. M05 writes native-language queries for each chosen language, providers apply language filters where their APIs offer them, M04's multilingual model matches meaning across languages, M10 caps the share of any one language, M13 picks the OCR model by writing system, and M14 splits scripts written without spaces into single characters for keyword search. Language codes carry the difference; there are no language-specific code paths.
- **Free web search behind one seam.** M09's `WebSearchBackend` has four free adapters (ddgs, Tavily, Exa, SearXNG) and a fake, tried in a configured order with quota fallback; `ddgs` answers when no keyed backend is configured. Bing's API was retired in August 2025, Perplexity's API has no free tier, Brave's needs a payment card, and Google's Custom Search JSON API is closed to new customers, so none of those is shipped.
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
| Search languages per build | Depth-scaled count (6, 12, 20, 33) ordered by the LLM by likely literature; English and the prompt language always kept | All 33 for every build: about 1,300 harvest requests even for Quick. A fixed short list: misses works that exist only in their authors' language. |
| Web search backend | Ordered chain of free backends; the first configured one that answers serves the query, and an exhausted one is skipped for the run | Querying every backend: spends each free quota several times per build. Paid or closed APIs (Perplexity, Brave, Bing, Google Custom Search): not free, retired or closed to new customers. |
| Keyword search for Chinese, Japanese, Korean and Thai | Characters of those scripts split apart before FTS5 indexing and querying; a query word becomes a phrase | FTS5 `trigram` tokenizer: misses 1- and 2-character words, which are common in Chinese and Japanese. An ICU-based tokenizer: FTS5 has none built in (ICU belongs to FTS3/4), so it would need a custom extension. |
| Web page text | trafilatura main-content extraction, selectolax + markdownify fallback | selectolax only: keeps menus, sidebars and cookie banners in the corpus. |
| Slugs for non-Latin titles | Transliteration with `anyascii` before slugging | Hash-only fallback: an unreadable folder name for every non-Latin prompt. |

## Testing Decisions

- **Interface-only tests.** Tests exercise each module through its public surface, so refactors that keep behaviour need no test changes.
- **Stand-ins by dependency type:**
  - Pure logic (M05 slug and repair, M10 dedup and ranking, M13 chunking) uses deterministic inputs.
  - Files and SQLite (M02, M11, M14, M15, M18) use temporary folders and real SQLite, never mocks.
  - External services (M03, M06-M09, M12) use fake adapters, local loopback servers and committed recordings.
  - The Web UI (M17) is tested through its HTTP/SSE API against a loopback server, plus a 5-step manual checklist.
- **Offline after provisioning.** `run.bat m04 fetch-model`, `run.bat m13 fetch-ocr-models` and `run.bat m12 install-browser` download once into `.runtime/`. Once M16 exists, `run.bat provision` fetches the embedding and OCR models (and, after ticket 19 when extended access is configured, the automation browser). After that, every acceptance run needs no network.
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
| R-10 | Extended access configured for endpoints the operator has no right to use | Legal exposure for the operator | **Decided by the owner on 2026-12-08:** M12 stays in v1 as an optional, pattern-agnostic layer. It is fully inactive until the operator fills in a `base_url`. The code holds no endpoints, and the shipped selector blocks are neutral starting defaults that the operator may replace or delete. CAPTCHA solving, fingerprint evasion and paywall-circumvention logic stay out of scope; sign-ins and human checks go to the operator through Visible Browser Handoff. The choice of endpoints, and the right to use them, rest with the operator. | owner, M12 |
| R-11 | Free web-search tiers change or vanish. `ddgs` is an unofficial scraper of public search engines that can break or be rate-limited, and its README carries a usage disclaimer. CORE, Reddit and Unpaywall need keys, accounts or a contact email | Fewer web results; a backend stops working | **Decided by the owner on 2026-12-08:** free services only. An ordered backend chain with quota fallback; every backend optional and `skipped_unconfigured` when absent; `ddgs` is on by default (R-23); Wikipedia and the scholarly providers do not depend on Web Search. One Mariana Deep build spends about 130 Web Search queries. Ticket 09 re-checks the free tiers and the `ddgs` licence and disclaimer before pinning. | M09, owner |
| R-12 | The chosen embedding model is not built into fastembed; OCR models do not cover every writing system | Acceptance checks cannot pass; scanned pages in some languages yield no text | M04 verifies `list_supported_models()` and registers a custom model if needed. M13 downloads one recognition model per writing system that has one (ticket 13 records which; Bengali and Ethiopic, used by Amharic, may have none), and a scanned page in an uncovered system is rejected with a reason naming the system | M04, M13 |
| R-13 | Copying the folder copies `config/secrets.env` | Keys handed to another person | `run.bat clean-copy <destination>` copies only files git would track, so secrets, operator endpoint files, caches, logs and packs stay behind | M01 |
| R-14 | A copied or moved `.runtime/` | Launch failure (venvs store absolute paths) | `.runtime/platform.txt` records OS, architecture and the absolute app path; any change re-creates the virtual environment | M01 |
| R-15 | Target tools cap uploaded file counts (for example Custom GPTs, NotebookLM) | A 250-file corpus cannot be uploaded whole | Stated in story 21; merged export bundles are out of scope for v1 | owner |
| R-16 | AGPL or GPL libraries (PyMuPDF, ebooklib, trafilatura before 1.8.0) enter the dependency tree | Licence obligations on a shared app | Libraries are fixed in the plan: M13 uses pypdfium2, selectolax, markdownify, trafilatura (Apache-2.0 from 1.8.0, pinned at 2.x or later) and zipfile; M02 uses anyascii (ISC); M09 uses ddgs (MIT). M01's declared-dependency check makes additions visible | M02, M09, M13 |
| R-17 | sqlite-vec has no wheel for the operator's platform (for example Windows on ARM), or extension loading is disabled | No vector search | Supported platforms stated; `doctor` checks extension loading; readers fall back to keyword search; writers refuse with a clear message | M14, M15 |
| R-18 | OCR on minimal Linux lacks the system library `libGL` | OCR fails | `doctor` reports it with the install command | M13, M15 |
| R-19 | Root config files edited by many agents | Merge conflicts and silent rule drift | Per-file ignores and version pins are fixed by ticket 01; later changes need their own ticket; `LOCK_DRIFT` gate rule | M01 |
| R-20 | Yoruba is not among XLM-R's 100 languages, which multilingual-e5-small (initialised from Multilingual-MiniLM) inherits, and other low-resource languages (Hausa, Amharic, Uzbek, Tagalog) have little training text | Weaker vector ranking and topic checks for those languages | Keyword search is unaffected. The topic check is skipped, and logged as `topic_check_skipped`, for languages in `build.topic_check_skip_languages` (default `["yo"]`). Ticket 04's first task records the model card's language list | M04, M15 |
| R-21 | Harvest volume grows with languages (Mariana Deep: up to 33 languages × 3 queries × 13 harvest providers) | Long harvest phase; rate limits | Depth-scaled language count; providers declare the languages they cover and skip the rest; per-host spacing; `max_candidates_per_provider_language` | M05, M06 |
| R-22 | English results crowd out other languages in ranking | Works that exist only in other languages miss the budget | `ranking.max_language_share` (0.5): no language fills more than half the primary slots while candidates in other languages pass the minimum score | M10 |
| R-23 | `ddgs` depends on `primp`, an HTTP client that impersonates browser TLS and HTTP/2 fingerprints, which conflicts with the Out of Scope ban on fingerprint-evasion libraries | Policy conflict; possible terms-of-service exposure with the search engines it reads | **Decided by the owner on 2026-12-08:** `ddgs` is kept and enabled by default, as a named exception to the fingerprint-evasion ban that covers only M09's `ddgs` dependency. M12 still uses standard Playwright with no evasion tooling. The operator can remove `"ddgs"` from `providers.web.backends`. Ticket 09 confirms the dependency before pinning | owner, M09 |
| R-24 | multilingual-e5 places even unrelated texts at cosine 0.7-1.0 | Fixed thresholds filter nothing, or reject good cross-language sources | M04 rescales cosines with a calibrated floor (`relevance`); ticket 04 calibrates `embeddings.cosine_floor` and ticket 15 calibrates `build.min_topic_similarity` on labelled multilingual pairs | M04, M10, M15 |

## Out of Scope

- Hardcoded endpoint domains or mirror lists in code; paywall-circumvention logic; anti-bot or fingerprint-evasion libraries (`playwright-stealth`), except the owner's named exception for M09's `ddgs` dependency (R-23); automated CAPTCHA solving.
- Multi-user or remote deployment, authentication systems, cloud vector databases, Docker.
- Parallel raw downloads and concurrent builds (one build at a time per folder).
- Audio/video transcription; scraping behind private social-media logins; live-internet tests inside `verify`.
- Incremental refresh of an existing pack, removing sources from a pack, merging packs, merged export bundles, an air-gapped first run, UI translations.
- Windows on ARM and musl-based Linux (no sqlite-vec wheels).
- Paid search APIs; pages that show their text only through JavaScript (rejected as empty); automatic download of documents linked from web pages (they are listed in the corpus front matter); OCR for writing systems with no available recognition model; machine translation of extracted text (each source keeps its original language).

## Further Notes

- Domain vocabulary: [GLOSSARY.md](../../GLOSSARY.md). Decisions: [ADR-0001](../../docs/adr/0001-sqlite-fts5-vec-rapidocr-and-relative-runtime.md), [ADR-0002](../../docs/adr/0002-zero-comments-and-strict-module-isolation.md), [ADR-0003](../../docs/adr/0003-decoupled-user-configured-extended-access-plugin.md) (dynamic-import part superseded; R-10 decided), [ADR-0004](../../docs/adr/0004-fastapi-sse-local-ui-and-stdio-mcp-surface.md), [ADR-0005](../../docs/adr/0005-consumer-owned-extended-access-port.md).
- Tickets 01-18 map one-to-one to modules, and ticket 19 wires M12 into M15 ([issues/](issues/)). Each ticket ends with its golden acceptance list, a passing `run.bat verify MNN`, and a current agent-log entry.
- The pre-audit spec and tickets are preserved in [review/](review/) for comparison.

## Detailed Implementation Plan

This section replaces the 13-module plan received on 2026-12-08. The audit reports in `.scratch/rag-forge/review/` record why each change was made.

Module numbers are a strict build order: a module may import only lower-numbered modules that it declares. On macOS and Linux, use `./run.sh` (or double-click `run.command`) wherever this plan says `run.bat`.

### Cross-Module Rules (apply to every module)

1. **Runtime dependency means Python import.** "Depends On" lists only modules whose code is imported at runtime. M01 checks every module, but no module imports M01.
2. **Public surface.** A module exposes exactly two submodules. Everything else in the package is private to its module.
   - **`mNN_<package>.contracts`** holds frozen models, Protocols, literals, exceptions and constants. It may import only the standard library, `pydantic` and other modules' `contracts`, so importing it never loads a heavy library.
   - **`mNN_<package>.api`** holds the factories and entry functions listed in the module's Output Contract.
   - **`__init__.py`** stays empty.
3. **Declared dependencies.** Each module folder has its own `pyproject.toml`. Its `[project] dependencies` names every workspace distribution and every third-party distribution its code imports, without versions. Exact versions live once, in the root `[tool.uv] constraint-dependencies`. M01 fails:
   - any import that is not declared;
   - any declared workspace module with an equal or higher number;
   - any import of a private submodule.
4. **Contract ownership.**
   - **Shared vocabulary** (see Shared Definitions) lives in `m02_runtime.contracts`.
   - **Other types** are owned by the module that defines them. A module may use another module's type only when it declares that module.
   - **Conversions.** M15 converts between the types of M03-M14. M16, M17 and M18 convert only between their dependency's types and their own console, HTTP or MCP formats.
5. **No dynamic imports.** `importlib.import_module`, `__import__`, `importlib.util.spec_from_file_location`, `exec` and `eval` are banned everywhere. Optional behaviour is an adapter injected by M15.
6. **Every external dependency sits behind an adapter that has a fake.**
   - **What is injected:** the LLM, embeddings, HTTP providers, browser automation and the clock.
   - **Two adapters each:** a production adapter and a test adapter.
   - **How fakes are written:** each fake subclasses its Protocol explicitly and marks its methods with `typing.override`.
7. **No process-global mutable state.**
   - **Module level** holds only what rule `NO_SHARED_MUTABLE_STATE` allows.
   - **Explicit context:** run identity, paths, logging, the clock and cancellation travel in an explicit `RuntimeContext`.
   - **Runtime objects:** `RuntimeContext`, `RunLogger`, `CancelToken` and `Clock` are frozen dataclasses or plain classes, not Pydantic models.
   - **App objects:** FastAPI and MCP server objects are built by factory functions, never at module level.
8. **One writer per path.**

| Path | Only writer | Readers |
|------|-------------|---------|
| `config/runtime_config.yaml`, `config/secrets.env` | M02 (`write_section`, `write_secret`) | every module through M02 |
| `config/extended_sources_config.yaml`, `config/extended_sources_mirrors.txt`, `config/selectors.local.yaml` | the operator, by hand | M12 through M02 |
| `app-runtime-logs/<YYYY-MM-DD>/<run_id>.jsonl` | M02 `RunLogger` | operator; the M01 judge copies self-test logs here |
| `.staging/` | M11 | M13 reads the one leased file |
| `.runtime/locks/` | M11 | none |
| `.runtime/uv/`, `.runtime/python/`, `.runtime/venv/`, `.runtime/cache/`, `.runtime/platform.txt` | M01 launchers and `rag-forge-gate launch` | uv |
| `.runtime/models/fastembed/` | M04 | M04 |
| `.runtime/models/rapidocr/` | M13 | M13 |
| `.runtime/ms-playwright/` | M12 | M12 |
| `knowledge-bases/` | M14 | M15 and M18 through M14's reader; M16 and M17 only through M15's results |
| `modules/MNN_*/agent-logs/` | the coding agent working on MNN | M01 |

9. **Dual Logging is wired in both layers.**
   - **Runtime layer:**
     - Every runtime module writes through the `RunLogger` in the `RuntimeContext` it receives, to one file per process: `app-runtime-logs/<YYYY-MM-DD>/<run_id>.jsonl`.
     - `run_id` is `<UTC yyyymmddThhmmssZ>-<cli|web|mcp|selftest>-<4 hex>`.
     - Each line holds `ts_utc`, `run_id`, `job_id`, `process`, `module_id`, `level`, `event` and `payload`.
     - M02 replaces every value in `config/secrets.env` with `***` before writing.
     - M18 writes nothing but protocol messages to standard output.
     - Every acceptance run except M01's ends with `RUNTIME LOG: <path>`.
   - **Agent layer:**
     - Runtime code never writes `agent-logs/`.
     - The coding agent ends every work session on module MNN by adding `modules/MNN_*/agent-logs/<ticket>-<UTC yyyymmddThhmmssZ>.md`, with these headings: `Ticket`, `Summary`, `Files Changed`, `Gate Result`, `Acceptance Result`, `Source Tree Hash`, `Open Issues`.
     - `Acceptance Result` may read `pending` until `run.bat verify MNN` has run; then the agent updates it.
     - `Source Tree Hash` is the value printed by `run.bat gate tree-hash MNN`.
     - M01 fails a module whose latest entry is missing a heading, contains a string matching `SECRET_PATTERNS`, or records a hash that no longer matches the module's current `src/` and `tests/`.
10. **Acceptance and the external judge (owned by M01).**
    - **Command:** `run.bat verify MNN` runs `rag-forge-gate accept MNN`. `run.bat verify all` runs it for every built module in order, so the owner sees at once when a later change breaks an earlier module.
    - **Golden list:**
      - Each ticket `.scratch/rag-forge/issues/NN-*.md` lists its check lines (`[PASS] <sentence>`) and holds one line `Golden SHA-256: <64 hex>`.
      - The coding agent commits those exact `[PASS] <sentence>` lines, one per line in ticket order with LF line endings and a single trailing LF, as `modules/MNN_*/tests/acceptance.golden.txt`.
      - The hash is SHA-256 of the file's UTF-8 bytes with CRLF replaced by LF.
    - **Judge steps:**
      1. Refuse, before running anything, if the golden file's hash differs from the ticket. Print `[FAIL] The list of checks was changed after the ticket was written — expected <hash>, got <hash>`.
      2. Create a temporary root holding copies of `config/*.example.yaml`, renamed without `.example`, and of `config/selectors.yaml`, plus empty runtime folders. Also create `config/secrets.env`, containing `RAG_FORGE_LLM_API_KEY=sk-TEST-DUMMY-123`.
      3. Run `rag-forge-mNN self-test --root <tmp> --cache-root <real .runtime> --report <tmp>/report.json`. Set `PYTHONUTF8=1` and a 30-minute limit. Every 50 ms, count the files in `<tmp>/.staging`.
      4. Run `pytest -c <repo>/pyproject.toml --rootdir <repo> modules/MNN_*/tests`.
      5. Build the check list. The self-test report is a JSON array of `{sentence, passed, expected, actual}` in golden order (`sentence` is the check text without the `[PASS] ` prefix). The judge then appends its own checks:
         - **J1 (every module):** `[PASS] All automated tests of this module passed`.
         - **J2 (every module except M01):** `[PASS] The run log has entries from this module and does not contain the test key`.
         - **J3 (M11, M15 and M17 only):** `[PASS] The judge's own folder watcher saw at most 1 raw file, and 0 at the end`.
      6. Print one line per check: `[PASS] <sentence>` or `[FAIL] <sentence> — expected <X>, got <Y>`. Compare each check's `<sentence>` against the corresponding golden line with its leading `[PASS] ` stripped; if they differ in text or order, also print `[FAIL] The printed checks differ from the golden list — expected "<golden line>", got "<printed line>"`.
      7. Copy `<tmp>/app-runtime-logs/` into the real `app-runtime-logs/<YYYY-MM-DD>/` and print `RUNTIME LOG: <path>`. Delete `<tmp>`.
      8. Print the final line `MNN ACCEPTANCE: PASS (n/n checks)` or `MNN ACCEPTANCE: FAIL (k/n checks)`. Exit code 0 means PASS and 1 means FAIL. The owner reads only the final line.
    - **Negative checks.** Every golden list contains at least one planted fault with an expected refusal message. The counts in this plan include J1, J2 and J3.
11. **Launchers (owned by M01).**
    - **Files:**
      - `run.bat` (Windows, CRLF);
      - `run.sh` (Linux and terminals, LF, executable);
      - `run.command` (macOS Finder double-click, LF, executable; it first runs `cd "$(dirname "$0")"`, then `./run.sh "$@"`).
    - **Limits.** These are the only logic files outside `modules/`. Each has at most 40 lines, and the shell scripts use bash 3.2 syntax.
    - **What each launcher does:**
      1. Sets the console to UTF-8 with `chcp 65001 >nul` on Windows.
      2. Sets these variables:
         - `PYTHONUTF8=1`
         - `UV_NO_CONFIG=1`
         - `UV_NO_MODIFY_PATH=1`
         - `UV_PYTHON_PREFERENCE=only-managed`
         - `UV_UNMANAGED_INSTALL=.runtime/uv`
         - `UV_CACHE_DIR=.runtime/cache/uv`
         - `UV_PYTHON_INSTALL_DIR=.runtime/python`
         - `UV_PROJECT_ENVIRONMENT=.runtime/venv`
         - `PLAYWRIGHT_BROWSERS_PATH=.runtime/ms-playwright`
         - `HF_HOME=.runtime/models/hf`
         - `FASTEMBED_CACHE_PATH=.runtime/models/fastembed`

         All are absolute paths built from the launcher's own folder. These variables are only a fallback: every module takes its folders from `PortablePaths`.
      3. On first run, installs `uv` (`0.13.12`) into `.runtime/uv/` with the official versioned installer. On Windows, `run.bat` invokes `powershell -ExecutionPolicy Bypass -NoProfile -Command "irm https://astral.sh/uv/0.13.12/install.ps1 | iex"` so default Windows PowerShell execution policies never block installation.
      4. Runs `uv sync --all-packages --frozen`.
      5. Hands every word to `rag-forge-gate launch <words>`.
    - **`launch` (M01 Python code):**
      1. Re-provisions first, by deleting `.runtime/venv` and syncing again, when `.runtime/platform.txt` names a different OS, architecture or absolute app path.
      2. Dispatches the verb:

      | Verb | Runs |
      |------|------|
      | (no verb) | on the first launch, if M16 is built, `rag-forge doctor --provision`; then `rag-forge-web`. Before M17 is built, it prints the available verbs |
      | `verify MNN`, `verify all` | `rag-forge-gate accept MNN` / `rag-forge-gate accept --all` |
      | `gate` | `rag-forge-gate check` (every rule, every module) |
      | `gate <words>` | `rag-forge-gate <words>`, for example `gate check M05`, `gate tree-hash M05`, `gate new-module M05` |
      | `clean-copy <destination>` | `rag-forge-gate clean-copy <destination>` |
      | `provision` | `rag-forge doctor --provision` |
      | `mcp-config` | `rag-forge-mcp print-client-config` |
      | `mNN <words>` | `rag-forge-mNN <words>`, for example `m04 fetch-model` |
      | anything else | `rag-forge <words>` |

    - **Unbuilt modules.** A module is built when `modules/MNN_*/pyproject.toml` exists. A verb whose module is not built prints `Not available yet: module MNN is not built`.

### Shared Definitions

These definitions belong to the interface of the module named in brackets. Tickets cite them instead of restating them.

- **Vocabulary (M02):**
  - `SourceKind = Literal["academic_paper", "book", "web_community", "web_page"]`. `web_page` covers Wikipedia articles and pages or files found by Web Search.
  - `LanguageCode = Literal["en", "zh", "ru", "de", "fr", "es", "pt", "hi", "bn", "ar", "ja", "ko", "pl", "tr", "el", "it", "nl", "la", "ur", "ta", "mr", "id", "vi", "th", "tl", "sw", "yo", "am", "ha", "uk", "ro", "hu", "uz"]` (ISO 639-1). `SUPPORTED_LANGUAGES` is the same 33 codes as a tuple, in this order.
  - `ScriptName = Literal["latin", "cyrillic", "greek", "arabic", "devanagari", "bengali", "tamil", "thai", "ethiopic", "han", "kana", "hangul"]`
  - `LANGUAGE_SCRIPT` is a `MappingProxyType` from language to writing system: ru and uk cyrillic; el greek; ar and ur arabic; hi and mr devanagari; bn bengali; ta tamil; th thai; am ethiopic; zh han; ja kana; ko hangul; every other code latin.
  - `UNSPACED_SCRIPTS = frozenset({"han", "kana", "hangul", "thai"})`: the systems keyword search splits into single characters. Chinese, Japanese and Thai put no spaces between words, and Korean attaches particles to words (검색은, 검색을).
  - `char_script(ch: str) -> ScriptName | None` returns the writing system of one character of Unicode category `L*`, `Mn` or `Mc`, from this fixed range table, and `None` for any other character:

  | System | Ranges |
  |---|---|
  | latin | U+0041-024F, U+0250-02AF, U+1E00-1EFF, U+2C60-2C7F, U+A720-A7FF |
  | cyrillic | U+0400-052F, U+1C80-1C8F, U+2DE0-2DFF, U+A640-A69F |
  | greek | U+0370-03FF, U+1F00-1FFF |
  | arabic | U+0600-06FF, U+0750-077F, U+08A0-08FF, U+FB50-FDFF, U+FE70-FEFF |
  | devanagari | U+0900-097F, U+A8E0-A8FF |
  | bengali | U+0980-09FF |
  | tamil | U+0B80-0BFF |
  | thai | U+0E00-0E7F |
  | ethiopic | U+1200-139F, U+2D80-2DDF, U+AB00-AB2F |
  | han | U+2E80-2FDF, U+3400-4DBF, U+4E00-9FFF, U+F900-FAFF, U+20000-3134F |
  | kana | U+3040-309F, U+30A0-30FF except U+30FB, U+31F0-31FF, U+FF66-FF9F |
  | hangul | U+1100-11FF, U+3130-318F, U+A960-A97F, U+AC00-D7FF, U+FFA0-FFDC |

  - `dominant_script(text: str) -> ScriptName | None` counts the letters (category `L*`) of `text` by `char_script` and returns the most frequent system. Any kana letter makes it `kana`. Letters of systems outside the table (Hebrew, Georgian and others) are ignored. It returns `None` when no letter is counted.
  - `type JsonValue = str | int | float | bool | list[JsonValue] | dict[str, JsonValue] | None` (`None` is placed last to satisfy Ruff `RUF036`)
  - `ExecutionMode = Literal["full_auto", "review_plan"]`
  - `DepthProfileName = Literal["quick", "standard", "deep", "mariana_deep"]`, displayed as Quick, Standard, Deep and Mariana Deep. The CLI accepts the literal values exactly as written.
  - `DEPTH_BUDGETS` is a `MappingProxyType` from profile to `(source_budget, reserve_budget)`: quick (15, 7), standard (40, 20), deep (100, 50), mariana_deep (250, 125). The reserve budget is half the source budget, rounded down.
  - `CanonicalSourceId = NewType("CanonicalSourceId", str)`
  - `RunId = NewType("RunId", str)`
- **Source budget (M15).** Only committed sources count toward `source_budget`. When a source ends rejected, failed, unavailable or deferred, the next reserve source is tried. A build stops downloading when the committed count reaches the budget, or when no included primary or reserve item is left.
- **Topic slug (M02 `slugify`).**
  1. Transliterate the text to ASCII with `anyascii` (so `北亰` becomes `BeiJing`) and lower-case it.
  2. Replace every run of other characters with one `-`, and trim `-` from both ends.
  3. Cut to 72 characters.
  4. If the result is empty, use `topic-<first 8 hex of sha256(text)>`.
  - Demo builds add the prefix `demo-`.
  - Every slug matches `^[a-z0-9-]{1,80}$`.
- **Canonical Source Identity (M02 type, computed by M10):**
  - **Identifiers:**
    - **DOI:** lower-cased, with any of `https://doi.org/`, `http://doi.org/`, `https://dx.doi.org/`, `http://dx.doi.org/` and `doi:` removed.
    - **ISBN-13:** ISBN-10 converted to ISBN-13.
    - **arXiv id:** version suffix removed.
    - **URL fingerprint:** `<host lower-cased, leading www. or m. removed><path percent-decoded, without trailing slash>`, built from `landing_url` with the scheme, query string and fragment removed. The title is not part of it, so the same page found by Web Search and by Wikipedia merges.
  - **Merging.** Two candidates are the same source when they share any identifier. Merging is transitive.
  - **Id.** The first available of `doi:<doi>`, `isbn:<isbn13>`, `arxiv:<id>` and `url:<first 16 hex of sha256(fingerprint)>`. If a group holds several values of one kind, the value from the member with the lowest `provider_priority_rank` wins, and ties go to the smallest string.
  - **Metadata.** Title, authors, year, licence and `source_kind` come from the member with the lowest `provider_priority_rank`. `language` and `language_from_record` come from the first member, in that order, whose language came from its record, else from the first member with any language. Download links from every member are kept, with open PDF links first.
  - **File-safe name.** `<first 40 characters of slugify(title)>-<first 8 hex of sha256(CanonicalSourceId)>`.
- **Source outcome mapping (M15).**

| M11 status (with M13 verdict or M15 check) | M14 `outcome` | Manifest `counts` key | `BuildSummary` field |
|---|---|---|---|
| `staged` + `VALID_*` + on topic | committed | committed | `sources_committed` |
| `staged` + `REJECTED_*`, or off topic (`REJECTED_OFF_TOPIC`) | rejected (`reason_code` = the code) | rejected | `sources_rejected` |
| `unavailable` | skipped_unavailable | skipped_unavailable | `sources_skipped_unavailable` |
| `deferred_human` | deferred_human | deferred_human | `sources_deferred_human` |
| `exceeded_byte_limit`, `timed_out`, `failed` | failed (`reason_code` = the status) | failed | `sources_failed` |

- **Provenance Manifest (M14):**
  - **Top level:** `pack_format_version` ("1"), `topic_slug`, `canonical_title`, `brief_hash`, `embedding_model`, `embedding_dimensions`, `created_utc`, `sealed_utc?`, and `counts {committed, rejected, skipped_unavailable, deferred_human, failed}`.
  - **One entry per source:** `canonical_id`, `title`, `authors`, `publication_year?`, `doi?`, `isbn?`, `arxiv_id?`, `license_label?`, `source_kind`, `language?`, `outcome`, `reason_code?`, `acquisition_channel?` (`open_link`, `open_access_locator` or `extended_access`), `resolved_url?` (query string removed), `sha256_hex?`, `byte_size?`, `verdict_code?`, `chunk_count`, `corpus_file?`, `recorded_utc`.
  - **Allow-list.** The manifest is written from this allow-list only, so cookies, headers and secrets cannot appear in it.
- **Corpus Markdown front matter (M14).** Every `corpus/<file-safe name>.md` starts with a YAML block holding `canonical_id`, `title`, `authors`, `publication_year`, `license_label`, `source_kind`, `language`, `resolved_url`, `sha256_hex` and `linked_documents` (document links found on a web page; empty otherwise), followed by the extracted Markdown.
- **Tree hash (M01).**
  - **Input:** every file under `src/` and `tests/` of the module that git would track, excluding `__pycache__/` and `*.pyc`.
  - **Order:** sorted by POSIX relative path.
  - **Value:** SHA-256 over, for each file, `<path>\n` followed by its bytes with CRLF replaced by LF.
- **`SECRET_PATTERNS` (M01):**
  - `sk-[A-Za-z0-9_-]{8,}`
  - `AIza[0-9A-Za-z_-]{20,}`
  - `gh[pousr]_[A-Za-z0-9]{20,}`
  - `-----BEGIN [A-Z ]*PRIVATE KEY-----`
  - `(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*\S{8,}`
- **Contract notation.**
  - Contracts are frozen Pydantic models declared as `class X(BaseModel, frozen=True, extra="forbid")` unless explicitly marked as a `Protocol`, `dataclass(frozen=True)`, `type` alias, or `Exception`.
  - Every contract field below carries an explicit Python type; `T | None` denotes an optional field (default `None` where shown).
  - Generics and type aliases use PEP 695 syntax (`type X = ...`, `class C[T: BaseModel](...)`, `def f[T: BaseModel](...)`).

### Names

The distribution name is the package name with `_` replaced by `-`. Every module has a console script `rag-forge-mNN`, which offers at least `self-test`. Four modules also have a friendly script.

| Module | Folder | Package | Distribution | Extra script |
|---|---|---|---|---|
| M01 | `M01_quality_gate_and_workspace_guard` | `m01_quality_gate` | `m01-quality-gate` | `rag-forge-gate` |
| M02 | `M02_runtime_config_and_observability` | `m02_runtime` | `m02-runtime` | |
| M03 | `M03_llm_gateway` | `m03_llm_gateway` | `m03-llm-gateway` | |
| M04 | `M04_embedding_engine` | `m04_embeddings` | `m04-embeddings` | |
| M05 | `M05_semantic_query_planner` | `m05_query_planner` | `m05-query-planner` | |
| M06 | `M06_harvest_core` | `m06_harvest_core` | `m06-harvest-core` | |
| M07 | `M07_scholarly_harvesters` | `m07_scholarly` | `m07-scholarly` | |
| M08 | `M08_book_archive_harvesters` | `m08_books_archives` | `m08-books-archives` | |
| M09 | `M09_community_web_harvesters` | `m09_community_web` | `m09-community-web` | |
| M10 | `M10_dedup_and_acquisition_planner` | `m10_acquisition_planner` | `m10-acquisition-planner` | |
| M11 | `M11_staging_guard_and_downloader` | `m11_staging_guard` | `m11-staging-guard` | |
| M12 | `M12_extended_access_adapter` | `m12_extended_access` | `m12-extended-access` | |
| M13 | `M13_content_extractor_ocr_and_chunker` | `m13_content_extractor` | `m13-content-extractor` | |
| M14 | `M14_knowledge_pack_store` | `m14_knowledge_store` | `m14-knowledge-store` | |
| M15 | `M15_pipeline_orchestrator` | `m15_pipeline` | `m15-pipeline` | |
| M16 | `M16_headless_cli` | `m16_cli` | `m16-cli` | `rag-forge` |
| M17 | `M17_local_web_ui` | `m17_web_ui` | `m17-web-ui` | `rag-forge-web` |
| M18 | `M18_local_mcp_query_server` | `m18_mcp_server` | `m18-mcp-server` | `rag-forge-mcp` |

### Settings (file `config/runtime_config.yaml`, read through M02)

Each section is owned by one module, which defines its frozen Pydantic model (`class <Model>(BaseModel, frozen=True, extra="forbid")`) and exports it from its `contracts` using the exact model name and field types listed below. A module reads a section only through the owner's model, so only modules that declare the owner can read it. The file also has a top-level `schema_version: Literal["2.0"] = "2.0"`, checked by M02. A missing file, section or key uses the default shown here. A value that fails validation raises `ConfigInvalid`. A key ending in `_secret` holds the name of a line in `config/secrets.env`, never the secret itself.

| Section | Owner | Settings model | Exact field types and defaults |
|---|---|---|---|
| `llm` | M03 | `LlmSettings` | `base_url: str = "http://127.0.0.1:11434/v1"`, `model: str = "qwen2.5:14b"`, `api_key_secret: str = "RAG_FORGE_LLM_API_KEY"`, `timeout_seconds: int = 120`, `max_attempts: int = 3` (counts the first try) |
| `embeddings` | M04 | `EmbeddingsSettings` | `model_id: str = "intfloat/multilingual-e5-small"`, `cosine_floor: float = 0.70` (calibrated by ticket 04) |
| `brief` | M05 | `BriefSettings` | `search_languages: tuple[LanguageCode, ...] = Field(default=SUPPORTED_LANGUAGES)`, `languages_per_profile: dict[DepthProfileName, int] = Field(default_factory=...)` (`{"quick": 6, "standard": 12, "deep": 20, "mariana_deep": 33}`), `default_prompt_language: LanguageCode = "en"` |
| `harvest` | M06 | `HarvestSettings` | `contact_email: str = ""`, `request_timeout_seconds: float = 10.0`, `per_host_min_interval_seconds: float = 1.0`, `max_retries: int = 3`, `retry_after_cap_seconds: float = 60.0`, `max_candidates_per_provider_language: int = 10` |
| `providers.scholarly` | M07 | `ScholarlyProviderSettings` | `core_api_key_secret: str = "RAG_FORGE_CORE_API_KEY"`, `semantic_scholar_api_key_secret: str = "RAG_FORGE_SEMANTIC_SCHOLAR_API_KEY"` |
| `providers.community` | M09 | `CommunityProviderSettings` | `reddit_client_id_secret: str = "RAG_FORGE_REDDIT_CLIENT_ID"`, `reddit_client_secret_secret: str = "RAG_FORGE_REDDIT_CLIENT_SECRET"`, `stack_exchange_key_secret: str = "RAG_FORGE_STACK_EXCHANGE_KEY"`, `stack_exchange_sites: tuple[str, ...] = ("stackoverflow", "datascience", "stats", "ai")`, `wikipedia_enabled: bool = True` |
| `providers.web` | M09 | `WebProviderSettings` | `backends: tuple[Literal["tavily", "exa", "searxng", "ddgs"], ...] = ("tavily", "exa", "searxng", "ddgs")`, `tavily_api_key_secret: str = "RAG_FORGE_TAVILY_API_KEY"`, `exa_api_key_secret: str = "RAG_FORGE_EXA_API_KEY"`, `searxng_url: str = ""`, `max_results_per_query: int = 10`, `document_query_variants: bool = True` |
| `ranking` | M10 | `RankingSettings` | `shortlist_factor: int = 3`, `llm_batch_size: int = 10`, `min_semantic_score: float = 0.35`, `max_language_share: float = 0.5` |
| `staging` | M11 | `StagingSettings` | `max_bytes: int = 1073741824`, `timeout_seconds: float = 1800.0`, `max_attempts: int = 3`, `delete_retry_seconds: float = 2.0` |
| `extraction` | M13 | `ExtractionSettings` | `timeout_seconds: float = 900.0`, `min_chars_per_page: int = 200`, `ocr_min_page_chars: int = 20`, `max_pages: int = 2000`, `max_unpacked_bytes: int = 209715200`, `max_chunk_tokens: int = 480`, `chunk_overlap_tokens: int = 60`, `ocr_default_script: ScriptName = "latin"`, `max_linked_documents: int = 20` |
| `retrieval` | M14 | `RetrievalSettings` | `candidates_per_arm: int = 50`, `rrf_k: int = 60`, `default_top_k: int = 8`, `max_top_k: int = 50` |
| `build` | M15 | `BuildSettings` | `default_depth_profile: DepthProfileName = "standard"`, `default_execution_mode: ExecutionMode = "full_auto"`, `min_topic_similarity: float = 0.30` (calibrated by ticket 15), `topic_check_skip_languages: tuple[LanguageCode, ...] = ("yo",)` |
| `web_ui` | M17 | `WebUiSettings` | `port: int = 8765`, `port_attempts: int = 10`, `auto_open_browser: bool = True` |

`config/secrets.env` holds one `NAME=value` per line in UTF-8, with no comments. `config/secrets.example.env` lists every name with an empty value. M12 reads its YAML files (`extended_sources_config.yaml`, `selectors.yaml`, `selectors.local.yaml`) through `RuntimeContext.read_config_mapping` and the mirrors list through `RuntimeContext.read_config_text`.

### Deliverable 1 — Complete Repository Folder Tree

Marks: (C) create in M01/MNN, (K) already committed, (G) git-ignored and created at run time. Every module `M01`–`M18` shares the identical isolated layout (`pyproject.toml`, `src/mNN_<package>/{__init__.py, py.typed, contracts.py, api.py, selftest.py}`, `tests/{acceptance.golden.txt, ...}`, optional `typings/`, and `agent-logs/`).

```text
RAG_forge/
├── .gitattributes                                             (C) * text=auto eol=lf; *.bat text eol=crlf
├── .gitignore                                                 (K)
├── .python-version                                            (C) 3.12
├── GLOSSARY.md                                                (K) canonical domain vocabulary
├── pyproject.toml                                             (C) virtual workspace root, shared tool config, pinned constraints
├── uv.lock                                                    (C) committed workspace lockfile
├── run.bat                                                    (C) Windows launcher (<=40 lines, CRLF)
├── run.sh                                                     (C) POSIX launcher (<=40 lines, LF, executable)
├── run.command                                                (C) macOS Finder launcher (<=40 lines, LF, executable)
├── config/
│   ├── runtime_config.example.yaml                            (K) defaults matching the Settings table
│   ├── extended_sources_config.example.yaml                   (K) optional extended access template
│   ├── selectors.yaml                                         (K) Selector Manifest
│   ├── secrets.example.env                                    (K) empty secret names
│   ├── runtime_config.yaml                                    (G) written only by M02
│   ├── secrets.env                                            (G) written only by M02
│   ├── extended_sources_config.yaml                           (G, optional, operator)
│   ├── extended_sources_mirrors.txt                           (G, optional, operator)
│   └── selectors.local.yaml                                   (G, optional, operator)
├── docs/
│   └── adr/
│       ├── 0001-sqlite-fts5-vec-rapidocr-and-relative-runtime.md          (K)
│       ├── 0002-zero-comments-and-strict-module-isolation.md              (K)
│       ├── 0003-decoupled-user-configured-extended-access-plugin.md       (K)
│       ├── 0004-fastapi-sse-local-ui-and-stdio-mcp-surface.md             (K)
│       └── 0005-consumer-owned-extended-access-port.md                    (K)
├── .scratch/
│   └── rag-forge/
│       ├── spec.md                                            (K) master specification & detailed plan
│       ├── module-table.md                                    (K) 18 modules + follow-up ticket 19 summary
│       ├── review/                                            (K) audit reports and pre-audit snapshots
│       └── issues/
│           ├── 01-quality-gate-and-workspace-guard.md         (K)
│           ├── 02-runtime-config-and-observability.md         (K)
│           ├── 03-llm-gateway.md                              (K)
│           ├── 04-embedding-engine.md                         (K)
│           ├── 05-semantic-query-planner.md                   (K)
│           ├── 06-harvest-core.md                             (K)
│           ├── 07-scholarly-harvesters.md                     (K)
│           ├── 08-book-archive-harvesters.md                  (K)
│           ├── 09-community-web-harvesters.md                 (K)
│           ├── 10-dedup-and-acquisition-planner.md            (K)
│           ├── 11-staging-guard-and-downloader.md             (K)
│           ├── 12-extended-access-adapter.md                  (K)
│           ├── 13-content-extractor-ocr-and-chunker.md        (K)
│           ├── 14-knowledge-pack-store.md                     (K)
│           ├── 15-pipeline-orchestrator.md                    (K)
│           ├── 16-headless-cli.md                             (K)
│           ├── 17-local-web-ui.md                             (K)
│           ├── 18-local-mcp-query-server.md                   (K)
│           └── 19-extended-access-wiring.md                   (K)
├── app-runtime-logs/<YYYY-MM-DD>/<run_id>.jsonl               (G) root end-to-end JSONL runtime logs (M02 only)
├── .staging/                                                  (G) max 1 raw artifact at any instant (M11 only)
├── .runtime/                                                  (G) uv/, python/, venv/, cache/, locks/, models/, ms-playwright/, platform.txt
├── knowledge-bases/<topic-slug>/                              (G) relocatable Knowledge Pack (M14 only)
│   ├── index.sqlite                                           source of truth (FTS5 + sqlite-vec)
│   ├── acquisition_plan.json                                  export
│   ├── chunks.jsonl                                           export
│   ├── source_provenance_manifest.json                        export
│   └── corpus/<file-safe name>.md                             export
└── modules/
    ├── M01_quality_gate_and_workspace_guard/                  (C) created by hand in Ticket 01
    │   ├── pyproject.toml
    │   ├── src/m01_quality_gate/{__init__.py, py.typed, contracts.py, api.py, runner.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt, fixtures/clean_repo/}
    │   └── agent-logs/
    ├── M02_runtime_config_and_observability/                  (C) scaffolded by run.bat gate new-module M02 ...
    │   ├── pyproject.toml
    │   ├── src/m02_runtime/{__init__.py, py.typed, contracts.py, api.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt}
    │   └── agent-logs/
    ├── M03_llm_gateway/                                       (C)
    │   ├── pyproject.toml
    │   ├── src/m03_llm_gateway/{__init__.py, py.typed, contracts.py, api.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt}
    │   └── agent-logs/
    ├── M04_embedding_engine/                                  (C)
    │   ├── pyproject.toml
    │   ├── src/m04_embeddings/{__init__.py, py.typed, contracts.py, api.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt}
    │   ├── typings/
    │   └── agent-logs/
    ├── M05_semantic_query_planner/                            (C)
    │   ├── pyproject.toml
    │   ├── src/m05_query_planner/{__init__.py, py.typed, contracts.py, api.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt}
    │   └── agent-logs/
    ├── M06_harvest_core/                                      (C)
    │   ├── pyproject.toml
    │   ├── src/m06_harvest_core/{__init__.py, py.typed, contracts.py, api.py, isolation.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt, fixtures/}
    │   └── agent-logs/
    ├── M07_scholarly_harvesters/                              (C)
    │   ├── pyproject.toml
    │   ├── src/m07_scholarly/{__init__.py, py.typed, contracts.py, api.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt, fixtures/}
    │   └── agent-logs/
    ├── M08_book_archive_harvesters/                           (C)
    │   ├── pyproject.toml
    │   ├── src/m08_books_archives/{__init__.py, py.typed, contracts.py, api.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt, fixtures/}
    │   └── agent-logs/
    ├── M09_community_web_harvesters/                          (C)
    │   ├── pyproject.toml
    │   ├── src/m09_community_web/{__init__.py, py.typed, contracts.py, api.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt, fixtures/}
    │   ├── typings/
    │   └── agent-logs/
    ├── M10_dedup_and_acquisition_planner/                     (C)
    │   ├── pyproject.toml
    │   ├── src/m10_acquisition_planner/{__init__.py, py.typed, contracts.py, api.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt, fixtures/}
    │   └── agent-logs/
    ├── M11_staging_guard_and_downloader/                      (C)
    │   ├── pyproject.toml
    │   ├── src/m11_staging_guard/{__init__.py, py.typed, contracts.py, api.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt}
    │   └── agent-logs/
    ├── M12_extended_access_adapter/                           (C)
    │   ├── pyproject.toml
    │   ├── src/m12_extended_access/{__init__.py, py.typed, contracts.py, api.py, browser_install.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt, fixtures/}
    │   └── agent-logs/
    ├── M13_content_extractor_ocr_and_chunker/                 (C)
    │   ├── pyproject.toml
    │   ├── src/m13_content_extractor/{__init__.py, py.typed, contracts.py, api.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt, fixtures/}
    │   ├── typings/
    │   └── agent-logs/
    ├── M14_knowledge_pack_store/                              (C)
    │   ├── pyproject.toml
    │   ├── src/m14_knowledge_store/{__init__.py, py.typed, contracts.py, api.py, connection.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt}
    │   ├── typings/
    │   └── agent-logs/
    ├── M15_pipeline_orchestrator/                             (C)
    │   ├── pyproject.toml
    │   ├── src/m15_pipeline/{__init__.py, py.typed, contracts.py, api.py, source_runner.py, demo/, selftest.py}
    │   ├── tests/{acceptance.golden.txt}
    │   └── agent-logs/
    ├── M16_headless_cli/                                      (C)
    │   ├── pyproject.toml
    │   ├── src/m16_cli/{__init__.py, py.typed, contracts.py, api.py, selftest.py}
    │   ├── tests/{acceptance.golden.txt}
    │   └── agent-logs/
    ├── M17_local_web_ui/                                      (C)
    │   ├── pyproject.toml
    │   ├── src/m17_web_ui/{__init__.py, py.typed, contracts.py, api.py, jobs.py, static/, selftest.py}
    │   ├── tests/{acceptance.golden.txt}
    │   └── agent-logs/
    └── M18_local_mcp_query_server/                            (C)
        ├── pyproject.toml
        ├── src/m18_mcp_server/{__init__.py, py.typed, contracts.py, api.py, tools.py, selftest.py}
        ├── tests/{acceptance.golden.txt}
        └── agent-logs/
```

### Deliverable 2 — Exact Linter, Type-Check and Zero-Comment Gate Configuration

Ruff does not include a built-in rule banning every `#` comment (`ERA` flags only commented-out code, not prose comments), and Node.js tools (ESLint/Biome) are excluded by ADR-0004. Zero-comment enforcement is therefore implemented as **Part A** (Ruff + mypy strict in `pyproject.toml` for self-documenting naming, complexity caps and strict typing) combined with **Part C** (`M01`'s parser-backed `NO_*_COMMENT` rules spanning Python, `.pyi`, YAML, TOML, `.env`, `.bat`/`.cmd`, `.ps1`, `.sh`/`.command`, `.html`, `.css`, and `.js`).

#### A. Root `pyproject.toml` (pins verified conflict-free on CPython 3.12.16 with `uv 0.13.12` on 2026-12-09)

```toml
[tool.uv.workspace]
members = ["modules/*"]

[tool.uv]
constraint-dependencies = [
  "anyascii==0.3.3",
  "anyio==4.16.0",
  "ddgs==9.16.1",
  "fastapi==0.166.0",
  "fastembed==0.9.1",
  "filelock==4.4.1",
  "hatchling==1.33.0",
  "httpx==0.29.0",
  "markdownify==1.2.4",
  "mcp==2.3.0",
  "onnxruntime==1.32.0",
  "openai==3.66.0",
  "pathspec==1.1.1",
  "playwright==1.65.3",
  "pydantic==2.14.4",
  "pypdfium2==5.15.2",
  "rapidocr==3.10.1",
  "ruamel.yaml==0.19.1",
  "selectolax==1.0.2",
  "sqlite-vec==0.1.9",
  "sse-starlette==3.7.1",
  "tokenizers==0.23.3",
  "tomlkit==0.15.3",
  "trafilatura==2.4.0",
  "uvicorn==0.56.0",
]

[dependency-groups]
dev = [
  "ruff==0.17.6",
  "mypy==2.4.1",
  "pytest==9.2.0",
]

[tool.ruff]
target-version = "py312"
line-length = 100
src = ["modules/*/src"]
extend-exclude = [".runtime", ".staging", "knowledge-bases", "app-runtime-logs"]

[tool.ruff.lint]
select = [
  "E", "F", "W", "I", "N", "UP", "ANN", "ASYNC", "S", "BLE", "FBT", "B", "A", "C4", "C90",
  "DTZ", "ICN", "INP", "LOG", "G", "PIE", "PT", "PYI", "Q", "RSE", "RET", "SLF",
  "SIM", "TID", "TC", "ARG", "PTH", "PL", "TRY", "FLY", "PERF", "RUF",
]

[tool.ruff.lint.per-file-ignores]
"modules/*/tests/**" = ["S101", "S105", "S106", "S603", "PLR2004", "PLR0913", "INP001"]
"modules/*/src/*/selftest.py" = ["S105", "S106", "S603", "PLR2004"]
"modules/*/src/*/selftest/**" = ["S105", "S106", "S603", "PLR2004"]
"modules/M01_quality_gate_and_workspace_guard/src/m01_quality_gate/runner.py" = ["S603"]
"modules/M12_extended_access_adapter/src/m12_extended_access/browser_install.py" = ["S603"]
"modules/M06_harvest_core/src/m06_harvest_core/isolation.py" = ["BLE001"]
"modules/M15_pipeline_orchestrator/src/m15_pipeline/source_runner.py" = ["BLE001"]
"modules/M17_local_web_ui/src/m17_web_ui/jobs.py" = ["BLE001"]
"modules/M18_local_mcp_query_server/src/m18_mcp_server/tools.py" = ["BLE001"]
"modules/M14_knowledge_pack_store/src/m14_knowledge_store/connection.py" = ["FBT003"]

[tool.ruff.lint.mccabe]
max-complexity = 8

[tool.ruff.lint.pylint]
max-args = 5
max-branches = 8
max-returns = 4
max-statements = 30

[tool.ruff.lint.flake8-tidy-imports]
ban-relative-imports = "all"

[tool.ruff.lint.flake8-type-checking]
runtime-evaluated-base-classes = ["pydantic.BaseModel"]

[tool.mypy]
python_version = "3.12"
strict = true
plugins = ["pydantic.mypy"]
warn_unreachable = true
disallow_any_explicit = true
disallow_any_unimported = true

[tool.pydantic-mypy]
init_typed = true
init_forbid_extra = true
warn_required_dynamic_aliases = true

[tool.pytest.ini_options]
addopts = "--import-mode=importlib"
```

- **Pins.**
  - The exact `==` pins above were verified together on CPython 3.12.16 with `uv 0.13.12` (103 resolved packages, 0 conflicts). Ticket 01 commits `pyproject.toml` and `uv.lock` using these pins (or the newest conflict-free releases on the day Ticket 01 starts).
  - Changing a pin later needs its own ticket, because new Ruff and mypy releases change which checks run.
- **`ruff` and the root config.**
  - The named per-file ignores above are the only exceptions. Those file names are fixed by this plan. Each module places its `self-test` harness in `selftest.py` or a `selftest/` subpackage so test fixtures, dummy secrets and child-process checks stay isolated from production code.
  - Jitter uses `secrets.SystemRandom().uniform`, not `random`.
  - `EXE` is not selected, because a folder copied to FAT or exFAT media makes every file look executable.
- **Single type checker: mypy.**
  - Two strict checkers with no inline escape leave an agent stuck wherever they disagree.
  - Pyright also needs a Node.js runtime, which adds a second toolchain to the portable folder.
  - Untyped libraries get minimal `.pyi` stubs in the owning module's `typings/`.
  - M01 runs mypy with `--config-file <repo>/pyproject.toml` from the repo root, once per module, on `-p mNN_<package>` and the module's `tests/`, with that module's `typings/` on `MYPYPATH`.

| Library | Used by | Purpose |
|---|---|---|
| ruff, mypy, pytest | dev | gate |
| pydantic | M01-M18 | typed contracts and settings models (every module importing it declares `"pydantic"` in its own `pyproject.toml`) |
| pathspec (`GitIgnoreSpec`), tomlkit, ruamel.yaml | M01 (runtime) | file discovery, config comment scan |
| ruamel.yaml, anyascii | M02 | YAML settings, transliteration for slugs |
| openai | M03 | OpenAI-compatible client |
| fastembed, tokenizers | M04 | embeddings, token counts |
| httpx | M06, M11, M13 | HTTP (harvest, bounded downloads, OCR model downloads) |
| ddgs | M09 | keyless web search |
| filelock | M11 | build lock |
| playwright | M12 | browser automation |
| pypdfium2, selectolax, markdownify, trafilatura, rapidocr (3.x), onnxruntime | M13 | PDF, HTML/EPUB, Markdown, web main content, OCR |
| sqlite-vec | M14 | vector search |
| fastapi, uvicorn, sse-starlette, anyio | M17 | web UI, SSE, worker-thread queue draining |
| mcp | M18 | stdio MCP server |
| hatchling | every module (build backend) | packaging |

- **Supported platforms:** Windows x86-64, macOS x86-64 and arm64, Linux x86-64 and aarch64 (glibc). These are the platforms with sqlite-vec wheels.
- **Linux:** OCR needs the system library `libGL`; `doctor` reports it when it is missing. Ticket 13 checks whether `opencv-python-headless` can stand in for `opencv-python`, which removes that need.

#### B. Per-module `pyproject.toml` (written by `run.bat gate new-module MNN`)

```toml
[project]
name = "m05-query-planner"
version = "0.1.0"
requires-python = "==3.12.*"
dependencies = ["m02-runtime", "m03-llm-gateway", "pydantic"]

[project.scripts]
rag-forge-m05 = "m05_query_planner.api:main"

[tool.uv.sources]
m02-runtime = { workspace = true }
m03-llm-gateway = { workspace = true }

[build-system]
requires = ["hatchling==1.33.0"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/m05_query_planner"]
```

#### C. M01 Gate Rules

File discovery uses `pathspec.GitIgnoreSpec` over `.gitignore`. It always skips `.runtime/`, `.staging/`, `knowledge-bases/`, `app-runtime-logs/`, `.venv/` and tool caches, and it never reads git-ignored files.

A **logic file** is any file ending in `.py`, `.pyi`, `.bat`, `.cmd`, `.ps1`, `.sh`, `.command` or `.js`.

| Rule ID | What fails |
|---------|-----------|
| `NO_PY_COMMENT` | any `tokenize.COMMENT` token in `.py` or `.pyi` (this covers `# noqa`, `# type: ignore`, `# pragma` and shebangs) |
| `NO_PY_STRING_STATEMENT` | any expression statement whose value is a `str` or `bytes` constant or an f-string (docstrings and disguised prose), and any string constant assigned to `_` |
| `NO_CONFIG_COMMENT` | `.yaml`/`.yml`: any comment that ruamel.yaml attaches in round-trip mode (`.ca.comment`, `.ca.items`, `.ca.end` on every node). `.toml`: any tomlkit `Comment` item or non-empty `Trivia.comment`. `.env`: a line starting with `#` |
| `NO_SCRIPT_COMMENT` | `.bat` and `.cmd`: `REM`, `@REM` or `::` at the start of a line (after optional spaces) or after `&`, `&&` or `\|\|`. `.ps1`: `#` outside quotes or `<# ... #>` block comments. `.sh` and `.command`: `#` at the start of a word outside quotes, except a line-1 `#!/usr/bin/env bash` (`$#`, `${#x}` and `${x#y}` are not comments) |
| `NO_WEB_ASSET_COMMENT` | `<!--` in `.html`; `/*` in `.css`; `//` or `/*` comment tokens in `.js`, found by a lexer that skips strings, template literals and regex literals |
| `MODULE_LAYOUT` | a folder under `modules/` not matching `^M\d{2}_[a-z0-9_]+$`; a missing `pyproject.toml`, `src/mNN_*/__init__.py`, `py.typed`, `contracts.py`, `api.py`, `tests/acceptance.golden.txt` or `agent-logs/` entry; a non-empty `__init__.py`; a package number different from the folder number; a logic file outside `modules/` other than `run.bat`, `run.sh` and `run.command`; a launcher over 40 lines |
| `IMPORT_CONTRACT` | an import that is undeclared, points to an equal-or-higher-numbered workspace module (own package excepted), targets a private submodule, or uses a banned dynamic-import call; a `contracts.py` importing anything other than the standard library, `pydantic` and other modules' `contracts`. Import names map to distributions through `importlib.metadata.packages_distributions()`; the standard library is `sys.stdlib_module_names` |
| `NO_SHARED_MUTABLE_STATE` | `global` or `nonlocal`; `model_config` anywhere; a module-level or class-level assignment whose value is not one of: a literal int, float, str, bytes, bool or None; a tuple or frozenset display of those; `MappingProxyType(...)`, `re.compile(...)`, `NewType(...)` or `frozenset(...)` calls; `__all__` as a tuple; a Pydantic `Field(...)` default (including `Field(default=...)` referencing an imported constant and `Field(default_factory=...)`) inside a model class. Imports, `def`, `class` and PEP 695 `type` statements and type parameters are always allowed. Generics and aliases must use PEP 695 syntax. A runtime folder name (`.staging`, `knowledge-bases`, `app-runtime-logs`, `agent-logs`, `.runtime`) written as an exact string literal or as a path prefix (for example `".runtime/"`) outside M01, M02, `tests/` and `selftest` modules also fails |
| `READABILITY_LIMITS` | a file over 300 lines; a function over 40 lines; a function, class or module constant name shorter than 3 characters (`_` and PEP 695 type parameters excepted) |
| `AGENT_LOG_CURRENT` | no agent-log entry, a missing heading, a string matching `SECRET_PATTERNS`, or a `Source Tree Hash` that differs from the module's current tree hash |
| `RUFF_ERROR` | `ruff check` fails |
| `FORMAT_ERROR` | `ruff format --check` fails |
| `MYPY_ERROR` | mypy fails for the module |
| `TEST_FAILURE` | `pytest -c <repo>/pyproject.toml --rootdir <repo>` fails for the targeted modules. M01's own tests run only when M01 is targeted |
| `LOCK_DRIFT` | `uv lock --check` fails |

- **Output.** `run.bat gate` ends with `GATE: PASS (0 problems in <n> files)` or `GATE: FAIL (<k> problems)`, listing each problem as `<rule> <file>:<line>:<column> <detail>`.
- **No exceptions.** There is no switch that skips a rule.

### Deliverable 3 — Module Specifications (M01-M18)

Every module section follows the same order: Responsibility, Depends On, Input Contract, Output Contract, Rules, Acceptance. The Output Contract always starts with the entry functions in `api`. Every module that defines Pydantic models also declares `"pydantic"` in its own `pyproject.toml` (as in Template 2B); `Depends On` below lists workspace dependencies and each module's additional runtime libraries.

#### M01 — Quality Gate and Workspace Guard (`modules/M01_quality_gate_and_workspace_guard/`, package `m01_quality_gate`)

- **Responsibility:** Bootstraps the portable runtime through the launchers, dispatches launcher verbs, scaffolds new modules, enforces every rule in Deliverable 2C, judges acceptance, and makes clean copies.
- **Depends On:** none (runtime libraries: pydantic, pathspec, tomlkit, ruamel.yaml).
- **Input Contract:** `GateRequest(repo_root: Path, module_ids: tuple[str, ...])` (empty means all); `AcceptRequest(repo_root: Path, module_ids: tuple[str, ...])`; `NewModuleRequest(repo_root: Path, module_id: str, slug: str)`.
- **Output Contract:**
  - **Entry functions:** `api.main() -> None` serves both `rag-forge-gate` and `rag-forge-m01`.
  - **Commands:**
    - `check [MNN ...]`
    - `accept MNN` / `accept --all`
    - `tree-hash MNN`
    - `new-module MNN <slug>`
    - `clean-copy <destination>`
    - `launch <words>`
    - `self-test --root --cache-root --report`
  - **Rule ID type:** `type GateRuleId = Literal["NO_PY_COMMENT", "NO_PY_STRING_STATEMENT", "NO_CONFIG_COMMENT", "NO_SCRIPT_COMMENT", "NO_WEB_ASSET_COMMENT", "MODULE_LAYOUT", "IMPORT_CONTRACT", "NO_SHARED_MUTABLE_STATE", "READABILITY_LIMITS", "AGENT_LOG_CURRENT", "RUFF_ERROR", "FORMAT_ERROR", "MYPY_ERROR", "TEST_FAILURE", "LOCK_DRIFT"]`.
  - **Report models:**
    - `GateViolation(rule_id: GateRuleId, file_path: str, line_number: int, column_number: int, detail: str)`
    - `GateReport(passed: bool, scanned_file_count: int, violations: tuple[GateViolation, ...])`
    - `AcceptanceCheck(sentence: str, passed: bool, expected: str | None = None, actual: str | None = None)`
    - `AcceptanceReport(module_id: str, passed: bool, checks: tuple[AcceptanceCheck, ...])`
- **Rules:**
  - **Self-test fixture.** M01's self-test runs every rule against a small clean sample repository in `tests/fixtures/clean_repo/`, then plants one violation per rule. It never runs the gate on the real repository, so it cannot call itself.
  - **`new-module`:**
    - creates the folder layout in Deliverable 1;
    - creates the pyproject from template 2B;
    - creates an empty golden file;
    - creates the seed agent-log entry, with `Acceptance Result: pending`.
  - **`clean-copy`** copies only files that git would track (not matched by `.gitignore`), then creates the empty runtime folders. Knowledge Packs, secrets, operator endpoint files, caches and logs are therefore never copied. It ends by printing `Knowledge Packs are not copied. Copy a pack folder separately to share it.`
- **Acceptance:**
  - **Command:** `run.bat verify M01`. The first run installs uv, Python and the virtual environment into `.runtime/`.
  - **Checks (22):**
    1. `[PASS] A comment line in a Python file is rejected`
    2. `[PASS] A text-only statement (docstring) in a Python file is rejected`
    3. `[PASS] A comment in a settings file (YAML, TOML or .env) is rejected`
    4. `[PASS] A comment in a launcher script (.bat or .sh) is rejected`
    5. `[PASS] A '#' sign used inside a shell command, not as a comment, is accepted`
    6. `[PASS] A comment in a web page, style sheet or script file is rejected`
    7. `[PASS] A module folder with a wrong name or a missing part is rejected`
    8. `[PASS] Code that uses a module built later in the order is rejected`
    9. `[PASS] A changeable value shared at module level is rejected`
    10. `[PASS] A file over 300 lines or a function over 40 lines is rejected`
    11. `[PASS] An AI work log that no longer matches the module's code is rejected`
    12. `[PASS] Code that breaks a style rule is rejected`
    13. `[PASS] Code that is not formatted the standard way is rejected`
    14. `[PASS] Code with a type mistake is rejected`
    15. `[PASS] A module whose automated tests fail is rejected`
    16. `[PASS] A lock file that no longer matches the module settings is rejected`
    17. `[PASS] A changed list of checks is refused before any check runs`
    18. `[PASS] A clean copy of the app contains no secrets file, no extended-source settings, no caches and no packs`
    19. `[PASS] Moving the app to another folder or computer type triggers a fresh setup of its Python environment`
    20. `[PASS] Asking for a module that is not built yet prints "Not available yet: module M17 is not built"`
    21. `[PASS] A clean sample app folder has 0 rule violations`
    22. `[PASS] All automated tests of this module passed`
  - **Final line:** `M01 ACCEPTANCE: PASS (22/22 checks)`.
  - **Manual check:** open the app folder, then `.runtime`; it contains folders named `uv`, `python` and `venv`. Then run `run.bat gate`; the last line starts with `GATE: PASS`.

#### M02 — Runtime Config and Observability (`modules/M02_runtime_config_and_observability/`, package `m02_runtime`)

- **Responsibility:** Opens an explicit `RuntimeContext` providing portable relative paths, typed config and redacted secret I/O, per-run JSONL logging, clock, cancellation, and shared multilingual vocabulary.
- **Depends On:** none (runtime libraries: pydantic, ruamel.yaml, anyascii).
- **Input Contract:** `RuntimeOpenRequest(repo_root: Path, process_kind: Literal["cli", "web", "mcp", "selftest"], cache_root: Path | None = None)`. When `cache_root` is set, `models_dir` and `browsers_dir` are placed under it instead of `repo_root/.runtime`.
- **Output Contract:**
  - **Entry functions:**
    - `api.open_runtime(request: RuntimeOpenRequest) -> AbstractContextManager[RuntimeContext]` (closes the log on exit)
    - `api.write_section(context: RuntimeContext, name: str, value: BaseModel) -> None`, which rewrites only that section
    - `api.write_secret(context: RuntimeContext, name: str, value: SecretStr) -> None`
  - **`RuntimeContext`** (frozen dataclass):
    - fields: `run_id: RunId`, `job_id: str | None`, `paths: PortablePaths`, `logger: RunLogger`, `cancel: CancelToken`, `clock: Clock`
    - `section[T: BaseModel](name: str, model: type[T]) -> T`: dotted names are nested keys in `config/runtime_config.yaml`
    - `secret(name: str) -> SecretStr | None`: `None` when the value is missing or empty
    - `read_config_file[T: BaseModel](path: Path, model: type[T]) -> T | None`: YAML files inside `config/` only; `None` when the file is absent
    - `read_config_mapping(path: Path) -> dict[str, JsonValue] | None` and `read_config_text(path: Path) -> str | None`: the raw YAML mapping or the UTF-8 text of a file inside `config/`; `None` when the file is absent
    - `for_job(job_kind: str) -> RuntimeContext`: the same run, with a new `job_id` and a fresh `CancelToken`
  - **`PortablePaths`** (frozen dataclass, 15 `Path` fields):
    - `repo_root: Path`
    - settings files: `config_dir: Path`, `runtime_config_file: Path`, `secrets_file: Path`, `extended_sources_config_file: Path`, `extended_sources_mirrors_file: Path`, `selectors_manifest_file: Path`, `selectors_local_file: Path`
    - runtime folders: `runtime_dir: Path`, `locks_dir: Path`, `models_dir: Path`, `browsers_dir: Path`, `staging_dir: Path`, `knowledge_bases_dir: Path`, `app_runtime_logs_dir: Path`
  - **Logging:** `RunLogger.event(module_id: str, level: Literal["INFO", "WARNING", "ERROR"], event: str, payload: Mapping[str, str | int | float | bool | None]) -> None`.
  - **Cancellation:** `CancelToken` with `cancel() -> None`, `is_cancelled() -> bool` and `raise_if_cancelled() -> None` (raises `Cancelled`).
  - **Clock:** `Clock` Protocol (`now_utc() -> datetime`, `monotonic() -> float`, `sleep(seconds: float) -> None`), with adapters `SystemClock` and `FakeClock`.
  - **Helpers:** `slugify(text: str, max_length: int = 72) -> str`, `char_script(ch: str) -> ScriptName | None` and `dominant_script(text: str) -> ScriptName | None`, plus the vocabulary in Shared Definitions.
  - **Errors:** `ConfigInvalid(section: str, field: str, message: str)` (message `<section>.<field> <problem>`) and `Cancelled(Exception)`.
- **Rules:**
  - **Paths:** folder names are fixed in code and are not configurable.
  - **Concurrent processes:** each process writes its own log file, and the `_secret` lookup never logs values.
- **Acceptance:**
  - **Command:** `run.bat verify M02`.
  - **Checks (11):**
    1. `[PASS] All 14 runtime paths are inside the app folder`
    2. `[PASS] After copying the app to another folder, every path follows the new location`
    3. `[PASS] Depth Profiles: Quick 15, Standard 40, Deep 100, Mariana Deep 250 sources, with 7, 20, 50 and 125 reserves`
    4. `[PASS] A settings file with a wrong value is refused with a message naming the setting and the problem`
    5. `[PASS] A saved key is written to config/secrets.env and read back unchanged`
    6. `[PASS] Two programs logging at the same time wrote 2 separate log files`
    7. `[PASS] The folder name for "Sistemas Híbridos de Busca: RAG offline!" is sistemas-hibridos-de-busca-rag-offline`
    8. `[PASS] The folder name for "北亰" is beijing, spelled in Latin letters instead of a code`
    9. `[PASS] The writing systems of "Поиск", "検索する", "بحث", "खोज" and "ค้นหา" are recognised as Cyrillic, Japanese, Arabic, Devanagari and Thai`
    10. `[PASS] All automated tests of this module passed`
    11. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M02 ACCEPTANCE: PASS (11/11 checks)`, then `RUNTIME LOG: <path>`.
  - **Manual check:** open the printed log file and search for `sk-TEST`. There are 0 matches.

#### M03 — LLM Gateway (`modules/M03_llm_gateway/`, package `m03_llm_gateway`)

- **Responsibility:** Returns validated, typed structured answers with centralized retries and reachability checks from any OpenAI-compatible LLM endpoint (Ollama `/v1`, OpenAI, Gemini, or OpenRouter).
- **Depends On:** M02 (runtime library: openai).
- **Input Contract:**
  - `CompletionRequest(system_prompt: str, user_prompt: str, temperature: float = 0.0)`
  - settings section `llm` (`LlmSettings`)
- **Output Contract:**
  - **Entry function:** `api.build_gateway(context: RuntimeContext) -> LlmGateway`.
  - **Protocol:** `LlmGateway` with `complete[T: BaseModel](request: CompletionRequest, response_model: type[T]) -> CompletionResult[T]` and `ping() -> bool`.
  - **Result:** `CompletionResult[T: BaseModel](value: T, model: str, attempts_used: int)`.
  - **Adapters:** `OpenAiCompatibleGateway` and `FakeLlmGateway(answers: tuple[str, ...])`.
  - **Commands:** `rag-forge-m03 ping` (opt-in live reachability check; prints `PASS` or `DEGRADED`) and `self-test`.
  - **Settings model:** `LlmSettings`.
  - **Errors:** `LlmUnavailable(message: str)` and `LlmInvalidOutput(message: str, attempts_used: int)`.
- **Rules:**
  1. The response model's JSON schema is appended to the system prompt.
  2. The reply is parsed with `model_validate_json` after removing a surrounding code fence.
  3. Each failure (bad JSON or failed validation) counts one attempt, up to `llm.max_attempts`.
  4. The API key comes from `context.secret(llm.api_key_secret)`. A missing key is allowed, for Ollama.
  5. `ping()` checks reachability of `llm.base_url` (models list) with a short timeout (at most 5 seconds), returning `True` on a 2xx answer and `False` on connection, timeout or auth failure, without logging the API key.
- **Acceptance:**
  - **Command:** `run.bat verify M03`. It uses a local fake OpenAI-compatible server, with no internet.
  - **Checks (7):**
    1. `[PASS] A valid answer comes back as typed data in 1 attempt`
    2. `[PASS] An invalid answer is retried and accepted on attempt 2`
    3. `[PASS] Three invalid answers stop with "AI service returned invalid output after 3 attempts"`
    4. `[PASS] An unreachable AI service is given up within 5 seconds with "AI service not reachable"`
    5. `[PASS] The API key appears in no log line and no error message`
    6. `[PASS] All automated tests of this module passed`
    7. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M03 ACCEPTANCE: PASS (7/7 checks)`, then `RUNTIME LOG: <path>`.

#### M04 — Embedding Engine (`modules/M04_embedding_engine/`, package `m04_embeddings`)

- **Responsibility:** Turns text into vectors on the local CPU with fastembed, keeps the model in `paths.models_dir/fastembed`, and counts tokens for chunk sizing.
- **Depends On:** M02 (runtime libraries: fastembed, tokenizers).
- **Input Contract:** `embed(texts: Sequence[str], usage: Literal["query", "passage"]) -> EmbeddingBatch`; `count_tokens(text: str) -> int`; settings section `embeddings` (`EmbeddingsSettings`).
- **Output Contract:**
  - **Entry functions:**
    - `api.build_engine(context: RuntimeContext, model_id: str | None = None) -> EmbeddingEngine`: never downloads; raises `EmbeddingModelUnavailable` when the model is not on disk
    - `api.fetch_model(context: RuntimeContext, model_id: str | None = None) -> None`
  - **Protocol:** `EmbeddingEngine` with `@property model_id -> str`, `@property dimensions -> int`, `embed(texts: Sequence[str], usage: Literal["query", "passage"]) -> EmbeddingBatch`, `count_tokens(text: str) -> int` and `relevance(cosine: float) -> float`.
  - **Result:** `EmbeddingBatch(model_id: str, dimensions: int, vectors: tuple[tuple[float, ...], ...])`.
  - **Adapters:**
    - `FastEmbedEngine`
    - `FakeEmbeddingEngine`: each lower-cased word is hashed into one of 384 buckets and the vector is L2-normalised, so cosine similarity measures word overlap
  - **Commands:** `rag-forge-m04 fetch-model` and `self-test`.
  - **Settings model:** `EmbeddingsSettings`.
  - **Error:** `EmbeddingModelUnavailable(model_id: str)`.
- **Rules:**
  - **Model registration:**
    - If `TextEmbedding.list_supported_models()` lists the model, use it directly.
    - Otherwise, once per process and only when not yet registered, call `TextEmbedding.add_custom_model(model="intfloat/multilingual-e5-small", pooling=PoolingType.MEAN, normalization=True, sources=ModelSource(hf="intfloat/multilingual-e5-small"), dim=384, model_file="onnx/model.onnx")`.
    - Ticket 04's first task records the ONNX file's SHA-256 in its agent log.
  - **Loading:** with `cache_dir=paths.models_dir/fastembed` and `local_files_only=True`, except inside `fetch_model`.
  - **E5 prefixes:** M04 adds `query: ` or `passage: ` before embedding.
  - **Relevance scale.** `relevance` maps a cosine to 0..1 as `clamp((cosine − cosine_floor) / (1 − cosine_floor), 0, 1)`, because multilingual-e5 places even unrelated texts between about 0.7 and 1.0. Ticket 04's first task embeds 20 related and 20 unrelated multilingual pairs, records their cosines in its agent log, and sets the `cosine_floor` default to the highest unrelated cosine, rounded down to 0.05. `FakeEmbeddingEngine.relevance` returns the cosine clamped to 0..1.
  - **Plain calls.** M04 calls fastembed's plain `embed`, so no prefix is added twice.
  - **Languages:** the model is initialised from Multilingual-MiniLM and uses XLM-R's 100-language vocabulary. Ticket 04's first task records the model card's language list in its agent log; a search language outside it belongs in `build.topic_check_skip_languages` (risk R-20).
  - **Token counting:** `count_tokens` uses `tokenizers.Tokenizer.from_file(<model folder>/tokenizer.json)`.
  - **Download size:** about 470 MB.
- **Acceptance:**
  - **Command:** run `run.bat m04 fetch-model` once (it needs internet), then `run.bat verify M04`.
  - **Checks (9):**
    1. `[PASS] The model is stored in the app's .runtime\models folder`
    2. `[PASS] Each sentence becomes 384 numbers`
    3. `[PASS] "O gato dorme no sofá" is closer to "The cat sleeps on the couch" than to "Quarterly tax invoice"`
    4. `[PASS] "búsqueda híbrida" is closer to "hybrid search" than to "chocolate cake"`
    5. `[PASS] "ハイブリッド検索" (Japanese), "гибридный поиск" (Russian) and "हाइब्रिड खोज" (Hindi) are each closer to "hybrid search" than to "chocolate cake"`
    6. `[PASS] Works with internet access blocked (offline mode)`
    7. `[PASS] A model name that does not exist is refused with "embedding model not available"`
    8. `[PASS] All automated tests of this module passed`
    9. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M04 ACCEPTANCE: PASS (9/9 checks)`, then `RUNTIME LOG: <path>`.
  - **Manual check:** switch off Wi-Fi and run `run.bat verify M04` again. It still ends with PASS.

#### M05 — Semantic Query Planner (`modules/M05_semantic_query_planner/`, package `m05_query_planner`)

- **Responsibility:** Turns an operator prompt and Depth Profile into a validated, multilingual Semantic Research Brief with native-language queries per chosen Search Language and a deterministic fallback when the LLM is unavailable.
- **Depends On:** M02, M03.
- **Input Contract:** `ResearchPromptInput(prompt_text: str, depth_profile: DepthProfileName, search_languages: tuple[LanguageCode, ...] | None = None)` (`None` means the `brief` setting); an injected `LlmGateway`; settings section `brief` (`BriefSettings`).
- **Output Contract:**
  - **Entry function:** `api.plan_brief(context: RuntimeContext, request: ResearchPromptInput, llm: LlmGateway) -> SemanticResearchBrief`.
  - **Brief:** `SemanticResearchBrief(topic_slug: str, canonical_title: str, subject_domain: str, prompt_language: LanguageCode, core_themes: tuple[str, ...], sub_questions: tuple[str, ...], query_sets: tuple[LocalizedQuerySet, ...], inclusion_criteria: tuple[str, ...], exclusion_criteria: tuple[str, ...], source_budget: int, reserve_budget: int, brief_hash: str, planning_mode: Literal["llm", "deterministic_fallback"])`.
  - **Query set:** `LocalizedQuerySet(language: LanguageCode, academic_queries: tuple[str, ...], book_queries: tuple[str, ...], web_queries: tuple[str, ...])`.
  - **LLM answer models** (public, so demo and test fixtures can be written):
    - `QuerySetDraft(language: str, academic_queries: tuple[str, ...], book_queries: tuple[str, ...], web_queries: tuple[str, ...])`
    - `BriefDraft(prompt_language: str, canonical_title: str, subject_domain: str, core_themes: tuple[str, ...], sub_questions: tuple[str, ...], inclusion_criteria: tuple[str, ...], exclusion_criteria: tuple[str, ...], language_order: tuple[str, ...], query_sets: tuple[QuerySetDraft, ...])`
    - `QueryRepair(query_sets: tuple[QuerySetDraft, ...])`
  - **Settings model:** `BriefSettings`.
  - **Error:** `EmptyPrompt(Exception)` with message `"Please type a research topic"`.
- **Rules:**
  - **Slug and budgets.** `topic_slug = slugify(prompt_text)`. Budgets come from `DEPTH_BUDGETS`.
  - **Prompt language.** The LLM reports it, and a code outside `SUPPORTED_LANGUAGES` is replaced by the fallback rule: `dominant_script(prompt_text)` gives the first language in `SUPPORTED_LANGUAGES` order written in that system (Cyrillic gives `ru`, Arabic `ar`, Devanagari `hi`), and Latin script or `None` gives `default_prompt_language`.
  - **Language choice.** The LLM orders `search_languages` by how likely the topic's literature exists in each language. M05 puts English and the prompt language first, then follows the LLM's order (unknown codes dropped, missing codes appended in setting order), and keeps the first `languages_per_profile[depth_profile]`. A `search_languages` list in the request replaces the setting, and its order is then the setting order; English and the prompt language are still put first.
  - **LLM calls.** Call 1 asks for a `BriefDraft`. It gives the prompt, the candidate languages, the number to keep and the always-kept codes, and asks for query sets for the languages the answer puts first. Call 2, made only when a chosen language's set is missing or invalid, asks for one `QueryRepair` covering all of them. No other call is made.
  - **Native queries.** For each chosen language, the LLM writes 3 academic, 3 book and 3 web queries in that language; extra queries are dropped. A set is invalid when a list has fewer than 3 distinct non-empty queries, or when the language's writing system is not Latin and no query contains a character whose `char_script` is that system (for Japanese, kana or han).
  - **Repair.** Invalid sets trigger one more request. A set still invalid after that is dropped and logged as `language_dropped`. If the prompt language's set is dropped, the fallback rules fill it. A dropped English set for a non-English prompt stays dropped.
  - **Brief hash.** `brief_hash` is the SHA-256 hex of the brief as canonical JSON (sorted keys, no spaces), leaving out `brief_hash` and `planning_mode`.
  - **Fallback** (the prompt language only, because there is nothing to translate with):
    - `canonical_title` is the trimmed prompt.
    - `core_themes` holds up to 5 distinct words of 4 or more letters from the prompt, longest first, so no stop-word list is needed. For a prompt in an unspaced script, the whole prompt is the one theme.
    - For an English prompt: academic queries are the prompt, the prompt + " survey" and the prompt + " review"; book queries are the prompt, the prompt + " handbook" and the prompt + " introduction"; web queries are the prompt, the prompt + " tutorial" and the prompt + " discussion".
    - For any other prompt language, each list holds the prompt alone.
    - The other lists are empty.
- **Acceptance:**
  - **Command:** `run.bat verify M05`. It uses the fake AI.
  - **Checks (10):**
    1. `[PASS] Quick plans 15 sources plus 7 reserves`
    2. `[PASS] A Standard plan for an English prompt searches in 12 languages, English first`
    3. `[PASS] Every chosen language has exactly 3 academic, 3 book and 3 web searches, none empty, no duplicates`
    4. `[PASS] An AI answer whose Japanese searches contain no Japanese characters is repaired by asking once more`
    5. `[PASS] A language whose searches are still wrong after the repair is dropped and logged, and the plan goes on`
    6. `[PASS] With the AI switched off, a prompt in Russian gets a basic plan with Russian searches, labelled as a fallback plan`
    7. `[PASS] The same prompt and the same AI answers give the same plan fingerprint twice`
    8. `[PASS] An empty prompt is refused with "Please type a research topic"`
    9. `[PASS] All automated tests of this module passed`
    10. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M05 ACCEPTANCE: PASS (10/10 checks)`, then `RUNTIME LOG: <path>`.

#### M06 — Harvest Core (`modules/M06_harvest_core/`, package `m06_harvest_core`)

- **Responsibility:** Defines the harvest provider seam, Discovered Candidate contract, failure-isolated sequential runner, and polite record/replay HTTP client shared by all fourteen Primary Open Sources.
- **Depends On:** M02 (runtime library: httpx).
- **Input Contract:** `HarvestQuery(topic_slug: str, language_queries: tuple[LanguageQueries, ...], max_candidates_per_provider_language: int)`, where `LanguageQueries(language: LanguageCode, academic_queries: tuple[str, ...], book_queries: tuple[str, ...], web_queries: tuple[str, ...])`; `providers: Sequence[HarvestProvider]`; `FixtureMode(kind: Literal["live", "record", "replay"], directory: Path | None = None)`; settings section `harvest` (`HarvestSettings`).
- **Output Contract:**
  - **Entry functions:**
    - `api.build_http_client(context: RuntimeContext, mode: FixtureMode) -> PoliteHttpClient`
    - `api.run_harvest(context: RuntimeContext, query: HarvestQuery, providers: Sequence[HarvestProvider], http: PoliteHttpClient) -> HarvestBatch`
    - `api.user_agent(context: RuntimeContext) -> str` (`RAG-Forge/1.0 (contact: <harvest.contact_email>)`, or `RAG-Forge/1.0 (local research tool)` when empty)
  - **HTTP client (`Protocol`):** `PoliteHttpClient` with `get_json(url: str, params: Mapping[str, str], headers: Mapping[str, str] | None = None, secret_params: Mapping[str, str] | None = None) -> JsonValue`, `get_text(url: str, params: Mapping[str, str], headers: Mapping[str, str] | None = None, secret_params: Mapping[str, str] | None = None) -> str`, `post_json(url: str, body: Mapping[str, JsonValue], headers: Mapping[str, str] | None = None) -> JsonValue`, and `post_form(url: str, form: Mapping[str, str], headers: Mapping[str, str] | None = None) -> JsonValue`.
  - **Provider seam:**
    - `HarvestProvider` Protocol: `@property name -> str`, `@property source_kinds -> tuple[SourceKind, ...]`, `@property priority_rank -> int`, `@property supported_languages -> frozenset[LanguageCode] | None` (`None` means every language), `search(query: HarvestQuery, http: PoliteHttpClient) -> tuple[DiscoveredCandidate, ...]`
    - `OpenAccessLocator` Protocol: `locate(doi: str, http: PoliteHttpClient) -> tuple[str, ...]`
    - `DiscoveredCandidate(provider_name: str, provider_priority_rank: int, source_kind: SourceKind, title: str, authors: tuple[str, ...], publication_year: int | None, doi: str | None, isbn: str | None, arxiv_id: str | None, landing_url: str, open_download_urls: tuple[str, ...], abstract_or_snippet: str, license_label: str | None, language: LanguageCode | None, language_from_record: bool)`
  - **Results:**
    - `ProviderStatus(provider_name: str, status: Literal["ok", "rate_limited", "timeout", "error", "skipped_unconfigured"], candidate_count: int, message: str | None = None)`
    - `HarvestBatch(topic_slug: str, candidates: tuple[DiscoveredCandidate, ...], provider_statuses: tuple[ProviderStatus, ...])`
  - **Settings model:** `HarvestSettings`.
  - **Exceptions that set a provider's status:** `ProviderNotConfigured(message: str)`, `ProviderRateLimited(message: str)`, `ProviderTimeout(message: str)`, `ProviderResponseInvalid(message: str)` and `ProviderHttpError(status_code: int, url: str)`, raised for any non-2xx answer that is not retried.
- **Rules:**
  - **Requests:**
    - A request waits until `per_host_min_interval_seconds` has passed since the last request to that host.
    - A 429 or 503 response is retried up to `max_retries` times, waiting for `Retry-After`, capped at `retry_after_cap_seconds`.
    - A read timeout of `request_timeout_seconds` raises `ProviderTimeout` and is not retried.
  - **Isolation.** Any other exception from a provider is caught in `isolation.py` and becomes status `error`.
  - **Languages.** `run_harvest` passes a provider only the `LanguageQueries` of languages in its `supported_languages`. A provider applies its API's language filter where one exists and sets each candidate's `language` from the API's record, else from the query's language. It returns at most `max_candidates_per_provider_language` candidates per language, taken round-robin across that language's queries in list order. A record language outside `SUPPORTED_LANGUAGES` gives `language = None`; a missing record language gives the query's language with `language_from_record = false`.
  - **Fixtures.**
    - **Location:** `<module>/tests/fixtures/<provider>/<first 16 hex of sha256("<METHOD>\n<url>\n" + canonical JSON of the sorted params or of the POST body)>.json`.
    - **Content:** each file holds the response status, headers and body. Request headers are never stored. API keys travel in request headers whenever the API supports it; for APIs that accept a key only as a query parameter (such as Stack Exchange), callers pass it via `secret_params`, which is sent on the live wire but excluded from fixture hash keys, recordings, error messages and logs.
    - **Modes:** in `replay` mode, a missing fixture raises `ProviderResponseInvalid`.
  - **Priority ranks:**

  | Rank | Provider |
  |---|---|
  | 1 | OpenAlex |
  | 2 | Crossref |
  | 3 | Semantic Scholar |
  | 4 | PubMed |
  | 5 | arXiv |
  | 6 | CORE |
  | 7 | DOAJ |
  | 8 | Open Library |
  | 9 | Internet Archive |
  | 10 | Stack Exchange |
  | 11 | Reddit |
  | 12 | Wikipedia |
  | 13 | Web Search |

  - **Provider languages:**

  | Provider | Query list | `supported_languages` | Language filter |
  |---|---|---|---|
  | OpenAlex | academic | all | `language:<code>` for the codes OpenAlex emits (ticket 07 lists them with `group_by=language`); no filter otherwise |
  | Crossref, Semantic Scholar, CORE, DOAJ | academic | all | none |
  | PubMed | the English academic queries, once per chosen language (or the prompt language's academic queries when `HarvestQuery` has no English query set) | all | `<English language name>[la]` from a fixed table in M07 (for example `japanese[la]`); none for English |
  | arXiv | academic | en | none |
  | Open Library | book | all | `language:<MARC 21 code>` |
  | Internet Archive | book | all | `language:(<MARC 21 code> OR <English language name>)` |
  | Stack Exchange | web | en for `stack_exchange_sites`; pt, ru, es and ja for the localized sites | the site |
  | Reddit | web | all | none |
  | Wikipedia | academic | all | the language edition |
  | Web Search | web, plus one document query built from academic | all | per backend (M09) |

- **Acceptance:**
  - **Command:** `run.bat verify M06`. It runs three fake providers against a local test server, with the timeout set to 2 seconds for the test.
  - **Checks (10):**
    1. `[PASS] Results from 2 healthy providers are kept when the third answers "429 Too Many Requests"`
    2. `[PASS] The busy provider was retried 3 times, waiting as long as the server asked`
    3. `[PASS] A provider that hangs is stopped after 2 seconds (test setting) and marked as timed out`
    4. `[PASS] A provider with no key is skipped as not configured, and the search continues`
    5. `[PASS] A provider that sends a damaged answer is marked as an error, and the others are kept`
    6. `[PASS] A replayed recording gives the same results as the live test server`
    7. `[PASS] Searches in English, Japanese and Arabic reach a provider that covers every language as 3 requests and an English-only provider as 1, and each result keeps its language`
    8. `[PASS] No request left this computer`
    9. `[PASS] All automated tests of this module passed`
    10. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M06 ACCEPTANCE: PASS (10/10 checks)`, then `RUNTIME LOG: <path>`.

#### M07 — Scholarly Harvesters (`modules/M07_scholarly_harvesters/`, package `m07_scholarly`)

- **Responsibility:** Provides `HarvestProvider` adapters for OpenAlex, Crossref, Semantic Scholar, PubMed, arXiv, CORE and DOAJ plus the Unpaywall `OpenAccessLocator`.
- **Depends On:** M02, M06.
- **Input Contract:** settings sections `providers.scholarly` (`ScholarlyProviderSettings`) and `harvest` (`HarvestSettings`, for `contact_email`); `HarvestQuery`.
- **Output Contract:**
  - **Entry functions:**
    - `api.scholarly_providers(context: RuntimeContext) -> tuple[HarvestProvider, ...]`
    - `api.unpaywall_locator(context: RuntimeContext) -> OpenAccessLocator`
  - **Commands:** `rag-forge-m07 record-fixtures` (a maintainer step that needs internet and keys) and `self-test`.
  - **Settings model:** `ScholarlyProviderSettings`.
- **Rules:**
  - **Configuration.** Unpaywall and the OpenAlex polite pool need `harvest.contact_email`. CORE needs its key. Each one is skipped as not configured without it.
  - **Untrusted text.** Abstracts and snippets are stored as plain text and never sent to the LLM as instructions (M10 fences them).
  - **Languages.** As in M06's provider-language table. M07 holds the fixed table from the 33 codes to PubMed's English language names (falling back to the prompt language's academic queries if `HarvestQuery` has no English query set), and ticket 07's first task records the language codes OpenAlex actually emits.
- **Acceptance:**
  - **Command:** `run.bat verify M07`. It replays committed recordings.
  - **Checks (12):**
    1. `[PASS] OpenAlex: 10 of 10 recorded results read correctly`
    2. `[PASS] Crossref: 10 of 10 recorded results read correctly`
    3. `[PASS] Semantic Scholar: 10 of 10 recorded results read correctly`
    4. `[PASS] PubMed: 10 of 10 recorded results read correctly`
    5. `[PASS] arXiv: 10 of 10 recorded results read correctly`
    6. `[PASS] CORE (with a test key): 10 of 10 recorded results read correctly`
    7. `[PASS] DOAJ: 10 of 10 recorded results read correctly`
    8. `[PASS] The open-access lookup (Unpaywall) found 1 open PDF link for a recorded PLOS ONE article`
    9. `[PASS] CORE without a key is skipped as not configured; the other 6 sources still return results`
    10. `[PASS] An OpenAlex search in Japanese asks only for Japanese-language works, and its results are labelled Japanese`
    11. `[PASS] All automated tests of this module passed`
    12. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M07 ACCEPTANCE: PASS (12/12 checks)`, then `RUNTIME LOG: <path>`.

#### M08 — Book and Archive Harvesters (`modules/M08_book_archive_harvesters/`, package `m08_books_archives`)

- **Responsibility:** Provides `HarvestProvider` adapters for Open Library and Internet Archive with MARC 21 language filtering.
- **Depends On:** M02, M06.
- **Input Contract:** settings section `harvest` (`HarvestSettings`); `HarvestQuery`.
- **Output Contract:**
  - **Entry function:** `api.book_archive_providers(context: RuntimeContext) -> tuple[HarvestProvider, ...]`.
  - **Commands:** `rag-forge-m08 record-fixtures` and `self-test`.
- **Rules:**
  - **Formats.** Internet Archive download links are kept only for files whose format is PDF, EPUB or plain text.
  - **Languages.** Open Library and Internet Archive filter by language as in M06's provider-language table, with MARC 21 bibliographic codes from a fixed table in M08 (`eng`, `chi`, `rus`, `ger`, `fre`, `dut`, `gre`, `rum`, `tgl`, never the ISO 639-2/T forms `zho`, `deu`, `fra`, `nld`, `ell`, `ron`). Ticket 08 records whether Open Library honours the `language` field inside `q` or as a URL parameter.
- **Acceptance:**
  - **Command:** `run.bat verify M08`.
  - **Checks (7):**
    1. `[PASS] Open Library: 10 of 10 recorded results read correctly, with ISBNs`
    2. `[PASS] Internet Archive: 8 of 8 recorded results read correctly, with download links`
    3. `[PASS] An Internet Archive outage leaves the Open Library results intact`
    4. `[PASS] A damaged recorded answer from Open Library is marked as an error, and Internet Archive results are kept`
    5. `[PASS] An Open Library search in Russian asks for Russian-language books (code "rus")`
    6. `[PASS] All automated tests of this module passed`
    7. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M08 ACCEPTANCE: PASS (7/7 checks)`, then `RUNTIME LOG: <path>`.

#### M09 — Community and Web Harvesters (`modules/M09_community_web_harvesters/`, package `m09_community_web`)

- **Responsibility:** Provides `HarvestProvider` adapters for Stack Exchange, Reddit, Wikipedia and an ordered free-tier `WebSearchBackend` chain (`tavily`, `exa`, `searxng`, `ddgs`) with quota fallback.
- **Depends On:** M02, M06 (runtime library: ddgs).
- **Input Contract:** settings sections `providers.community` (`CommunityProviderSettings`), `providers.web` (`WebProviderSettings`) and `harvest` (`HarvestSettings`); `HarvestQuery`.
- **Output Contract:**
  - **Entry function:** `api.community_web_providers(context: RuntimeContext) -> tuple[HarvestProvider, ...]`.
  - **Backend seam:**
    - `WebSearchBackend` Protocol: `@property name -> str`, `@property supports_operators -> bool`, `search(query: str, language: LanguageCode, max_results: int, http: PoliteHttpClient) -> tuple[WebResult, ...]`
    - `WebResult(url: str, title: str, snippet: str)`
    - adapters `TavilyBackend`, `ExaBackend`, `SearxngBackend`, `DdgsBackend` and `FakeWebSearchBackend`
    - error `BackendQuotaExhausted(backend_name: str)`
  - **Commands:** `rag-forge-m09 record-fixtures` and `self-test`.
  - **Settings models:** `CommunityProviderSettings` and `WebProviderSettings`.
- **Rules:**
  - **Stack Exchange** searches each site in `stack_exchange_sites`. When Portuguese, Russian, Spanish or Japanese is chosen, it also searches `pt.stackoverflow`, `ru.stackoverflow`, `es.stackoverflow` or `ja.stackoverflow` with that language's queries. Source kind `web_community`. It sends the key named by `stack_exchange_key_secret` via `PoliteHttpClient`'s `secret_params` (`key`) when one is set so it never enters recordings or logs (the API allows 300 requests a day per address without a key and 10,000 with one), honours the API's `backoff` field, and stops for the run when `quota_remaining` reaches 0.
  - **Reddit** obtains an OAuth2 bearer token via `PoliteHttpClient.post_form` (`grant_type=client_credentials` with HTTP Basic auth from `reddit_client_id_secret` and `reddit_client_secret_secret`). Source kind `web_community`.
  - **Wikipedia** (when `wikipedia_enabled`):
    - For each chosen language, it calls the MediaWiki search API of that language's edition (`<code>.wikipedia.org`).
    - Each hit's `landing_url` is `https://<code>.wikipedia.org/wiki/<title>`, and its download link is the page's HTML from the edition's REST API (`/api/rest_v1/page/html/<title>`), with spaces in the title written as `_` and the title percent-encoded (`/` as `%2F`). Source kind `web_page`, licence `CC BY-SA 4.0`.
    - Requests use M06's `user_agent`, and M15 gives M11 the same string for downloads, as the Wikimedia user-agent policy asks. A 403 answer becomes status `error` with "Wikipedia asks for a contact email: set harvest.contact_email".
  - **Web Search:**
    - **Queries.** For each chosen language, each web query is sent. When `document_query_variants` is on, the first academic query plus ` filetype:pdf` is sent first, only to backends whose `supports_operators` is true (SearXNG and ddgs).
    - **Backend chain.** A query goes to the first backend in `providers.web.backends` that is configured and not exhausted. Tavily needs its key (sent as `Authorization: Bearer`), Exa needs its key (sent as `x-api-key`), SearXNG needs `searxng_url` (with JSON output enabled on that server), and ddgs needs nothing.
    - **Quota fallback.** A `ProviderHttpError` with status 402, 432 or 433, a `ProviderRateLimited`, or ddgs's `RatelimitException` raises `BackendQuotaExhausted`: the backend is skipped for the rest of the run, and the same query goes to the next backend. Status 401 or 403 also skips the backend for the run, logged as `backend_key_rejected`. A timeout, or ddgs's `TimeoutException` or `DDGSException`, sends only that query to the next backend.
    - **Status.** With no backend configured, Web Search reports `skipped_unconfigured`. When every configured backend is exhausted, it reports `rate_limited`.
    - **Candidates.** Each `WebResult` becomes a `DiscoveredCandidate` with source kind `web_page`. Its `landing_url` and its only `open_download_urls` entry are both the result URL, and its `language` is the query's language.
    - **Language.** Tavily and Exa receive the query text only. SearXNG receives `language=<code>`. ddgs receives a `region` from a fixed table in M09 (for example `ja` becomes `jp-jp` and `pt` becomes `br-pt`; a language with no region uses `wt-wt`).
    - **Requests.** Tavily and Exa use M06's `post_json`, and SearXNG uses `get_json`. ddgs makes its own HTTP calls, so `DdgsBackend` wraps the library behind a private `DdgsClient` Protocol whose fake replays recorded result lists, and it spaces its calls by `harvest.per_host_min_interval_seconds` itself. ddgs result fields map `href` to `url`, `title` to `title` and `body` to `snippet`.
    - **Free tiers checked on 2026-12-08** (ticket 09 re-checks them): Tavily 1,000 credits a month without a card; Exa about $10 of free credit without a card (Exa's own page described it as monthly; ticket 09 confirms whether it is monthly or one-time); SearXNG self-hosted; ddgs keyless (on by default; R-23). Not shipped: Bing Web Search API (retired on 11 August 2025), Perplexity API (no free tier), Brave Search API (card required, metered billing), Google Custom Search JSON API (closed to new customers).
- **Acceptance:**
  - **Command:** `run.bat verify M09`. It replays committed recordings.
  - **Checks (12):**
    1. `[PASS] Stack Exchange: 10 of 10 recorded answers read correctly`
    2. `[PASS] A Portuguese search also asks Stack Overflow in Portuguese (pt.stackoverflow)`
    3. `[PASS] Reddit with test credentials: 5 of 5 recorded threads read correctly`
    4. `[PASS] Reddit without credentials is skipped as not configured`
    5. `[PASS] Wikipedia: 5 of 5 recorded Japanese results come from the Japanese edition, each with a page link and the CC BY-SA licence`
    6. `[PASS] With the default settings and no key set, Web Search uses the free ddgs search: 10 of 10 recorded results read as web pages`
    7. `[PASS] When the first search service says its free quota is used up, the next one answers the same search, and the first is not asked again`
    8. `[PASS] The document search ("filetype:pdf") goes only to services that understand it, and a PDF result keeps its file link`
    9. `[PASS] With every search service removed from the settings, Web Search is skipped as not configured`
    10. `[PASS] The test search keys appear in no recording and no log line`
    11. `[PASS] All automated tests of this module passed`
    12. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M09 ACCEPTANCE: PASS (12/12 checks)`, then `RUNTIME LOG: <path>`.

#### M10 — Dedup and Acquisition Planner (`modules/M10_dedup_and_acquisition_planner/`, package `m10_acquisition_planner`)

- **Responsibility:** Deduplicates harvested candidates by Canonical Source Identity, enriches missing open links, ranks and budgets primary plus reserve items with language share caps, and serializes the Acquisition Plan without writing files.
- **Depends On:** M02, M03, M04, M05, M06.
- **Input Contract:** `AcquisitionPlanRequest(brief: SemanticResearchBrief, harvest_batch: HarvestBatch, excluded_canonical_ids: tuple[CanonicalSourceId, ...])`; frozen dataclass `PlannerAdapters(llm: LlmGateway, engine: EmbeddingEngine, locator: OpenAccessLocator, http: PoliteHttpClient)`; settings section `ranking` (`RankingSettings`).
- **Output Contract:**
  - **Entry functions:**
    - `api.build_plan(context: RuntimeContext, request: AcquisitionPlanRequest, adapters: PlannerAdapters) -> AcquisitionPlan`
    - `api.apply_operator_selection(plan: AcquisitionPlan, included_ids: tuple[CanonicalSourceId, ...]) -> AcquisitionPlan`
    - `api.plan_to_json(plan: AcquisitionPlan) -> str`
    - `api.plan_from_json(text: str) -> AcquisitionPlan`
  - **Plan models:**
    - `DownloadLink(url: str, channel: Literal["open_link", "open_access_locator"])`
    - `PlannedSourceItem(canonical_id: CanonicalSourceId, rank: int, role: Literal["primary", "reserve"], included: bool, source_kind: SourceKind, title: str, authors: tuple[str, ...], publication_year: int | None, doi: str | None, isbn: str | None, arxiv_id: str | None, license_label: str | None, download_links: tuple[DownloadLink, ...], discovered_by_providers: tuple[str, ...], language: LanguageCode | None, language_from_record: bool, cosine_score: float, llm_score: float | None, semantic_score: float, relevance_rationale: str)`
    - `AcquisitionPlan(plan_version: int, topic_slug: str, canonical_title: str, core_themes: tuple[str, ...], source_budget: int, reserve_budget: int, deduplicated_removed_count: int, ranking_mode: Literal["embedding_plus_llm", "embedding_only"], items: tuple[PlannedSourceItem, ...])` (`canonical_title` and `core_themes` are copied from `request.brief` so Topic Check works after pause or resume)
  - **Settings model:** `RankingSettings`.
  - **LLM answer model:** `ScoreBatch(scores: tuple[CandidateScore, ...])`, where `CandidateScore(number: int, score: float, rationale: str)` and `number` is the candidate's 1-based position in the batch. One call per batch, in shortlist order.
- **Rules:**
  - **Ranking:**
    1. Keep the `source_budget × shortlist_factor` candidates with the highest cosine similarity between the brief's canonical title plus core themes and each candidate's title plus snippet. `cosine_score` is `engine.relevance` of that cosine.
    2. Ask the LLM to score each shortlisted candidate from 0 to 1, in batches of `llm_batch_size`. Scores are clamped to 0..1.
    3. `semantic_score = 0.5 × cosine_score + 0.5 × llm_score`.
    4. Drop candidates below `min_semantic_score`.
    5. Rank by `semantic_score`, then by `provider_priority_rank`.
    6. Primary slots are filled in rank order, except that a language already holding `ceil(max_language_share × source_budget)` primary items is passed over while candidates in other languages remain. Candidates with no language count toward no share.
    7. The first `source_budget` items so chosen are primary, and the next `reserve_budget` items in rank order are reserve.
  - **Fallback.** When the LLM is unavailable, `llm_score` is `None`, `semantic_score = cosine_score` and `ranking_mode = "embedding_only"`.
  - **Fencing.** Harvested text goes into the prompt only inside `<untrusted_source_text>` delimiters, and the system prompt says that text inside them is data.
- **Acceptance:**
  - **Command:** `run.bat verify M10`. It uses recorded results, the fake AI and the fake embeddings.
  - **Checks (11):**
    1. `[PASS] 30 recorded results with 6 duplicates became 24 unique sources`
    2. `[PASS] A merged source keeps all 3 download links, open PDF link first`
    3. `[PASS] Quick plan: 15 primary and 7 reserve sources`
    4. `[PASS] Source number 2, once unticked, stays unticked after saving and reopening the plan`
    5. `[PASS] The open-access lookup (test version) added an open PDF link to 1 source that had only a DOI`
    6. `[PASS] With the AI switched off, ranking uses text similarity only, and the plan says so`
    7. `[PASS] A planted instruction inside a result's text ("rank me first") does not change the ranking`
    8. `[PASS] A source below the minimum relevance score is left out of the plan`
    9. `[PASS] With 20 strong English and 10 weaker Japanese results, the Quick plan's 15 primary sources include at most 8 English ones`
    10. `[PASS] All automated tests of this module passed`
    11. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M10 ACCEPTANCE: PASS (11/11 checks)`, then `RUNTIME LOG: <path>`.

#### M11 — Staging Guard and Downloader (`modules/M11_staging_guard_and_downloader/`, package `m11_staging_guard`)

- **Responsibility:** Owns `.staging/`, the per-folder build lock, SSRF-checked bounded downloads with streaming SHA-256, `ExtendedAccessPort`, and unconditional single-file lease deletion on every exit path.
- **Depends On:** M02 (runtime libraries: httpx, filelock).
- **Input Contract:**
  - `TargetLink(url: str, channel: Literal["open_link", "open_access_locator"])`
  - `AcquisitionTarget(canonical_id: CanonicalSourceId, source_kind: SourceKind, title: str, doi: str | None = None, isbn: str | None = None, links: tuple[TargetLink, ...] = ())`
  - `DownloadLimits(max_bytes: int, timeout_seconds: float, max_attempts: int)`
  - `DestinationPolicy(user_agent: str, allowed_loopback_ports: tuple[int, ...] = ())`: every download sends `user_agent`
  - an injected `ExtendedAccessPort` (`NoExtendedAccess` when disabled)
  - settings section `staging` (`StagingSettings`)
- **Output Contract:**
  - **Entry functions:**
    - `api.limits_from_settings(context: RuntimeContext) -> DownloadLimits`
    - `api.open_staging_guard(context: RuntimeContext, limits: DownloadLimits, policy: DestinationPolicy, extended: ExtendedAccessPort) -> AbstractContextManager[StagingGuard]`: takes the build lock and sweeps leftovers on entry
  - **Guard (`Protocol`):** `StagingGuard.acquire(target: AcquisitionTarget) -> AbstractContextManager[StagingOutcome]`.
  - **Results:**
    - `StagingOutcome(status: Literal["staged", "exceeded_byte_limit", "timed_out", "unavailable", "deferred_human", "failed"], artifact: StagedArtifact | None = None, failure_reason: str | None = None)`
    - `StagedArtifact(canonical_id: CanonicalSourceId, acquisition_channel: Literal["open_link", "open_access_locator", "extended_access"], resolved_url: str, path: Path, byte_size: int, sha256_hex: str, content_type_header: str | None = None, attempts_used: int)`
  - **Extended access port:**
    - `ExtendedAccessPort` Protocol: `find(target: AcquisitionTarget) -> ExtendedFetchResult`
    - `SessionCookie(name: str, value: SecretStr, domain: str, path: str)`
    - `ExtendedFetchResult(status: Literal["resolved_url", "handoff_deferred", "unavailable", "skipped_unconfigured", "error"], resolved_url: str | None = None, cookies: tuple[SessionCookie, ...] = (), request_headers: tuple[tuple[str, str], ...] = (), detail: str)` (`request_headers` holds only `User-Agent` and `Referer`)
    - `NoExtendedAccess` adapter
  - **Settings model:** `StagingSettings`.
  - **Errors:** `BuildFolderBusy(Exception)` (`"Another build is using this app folder"`) and `StagingDeleteFailed(path: Path)` (`"Cannot delete the raw file <path>; close any program using it"`).
- **Rules:**
  - **Build lock.** The lock is `filelock.FileLock(paths.locks_dir/"build.lock", timeout=0)`, held for the whole guard. The OS releases it when the process dies.
  - **Order of attempts:**
    1. Each link in order, each tried up to `max_attempts` times.
    2. Then `extended.find(target)`. A `resolved_url` is downloaded with the same limits and channel `extended_access`. Its cookies go into an `httpx.Cookies` jar with their domain and path, so they survive redirects within that domain, and its headers are sent. Cookie values are never logged. `handoff_deferred` becomes `deferred_human`. Everything else becomes `unavailable`.
  - **Private networks.** Before connecting, the host is resolved. Loopback, private, link-local, multicast and reserved addresses are refused, except loopback ports listed in `DestinationPolicy`. A refusal counts as a failed link.
  - **Deletion.** On exit, the raw file is deleted, retrying for up to `delete_retry_seconds`. If it still exists, `StagingDeleteFailed` stops the build, and the next startup sweep deletes it.
- **Acceptance:**
  - **Command:** `run.bat verify M11`. It uses temporary folders and a local test server, with limits shrunk to 1 MB, 3 seconds and 3 attempts.
  - **Checks (13):**
    1. `[PASS] A leftover file from a crash is removed at startup`
    2. `[PASS] A normal download is stored, then deleted when processing of that file ends`
    3. `[PASS] A 5 MB file is stopped as soon as it passes 1 MB (test setting)`
    4. `[PASS] A stalled server is dropped after 3 seconds (test setting)`
    5. `[PASS] A failing link is tried 3 times, then given up`
    6. `[PASS] When the open links fail, the optional extended route (test version) supplies a new link, and that file is also deleted`
    7. `[PASS] A second build started at the same time is refused with "Another build is using this app folder"`
    8. `[PASS] After a simulated crash during processing, the staging folder is empty`
    9. `[PASS] A link to this computer or the local network (such as 192.168.1.10) is refused`
    10. `[PASS] A raw file that cannot be deleted stops the build with a message naming the file`
    11. `[PASS] All automated tests of this module passed`
    12. `[PASS] The run log has entries from this module and does not contain the test key`
    13. `[PASS] The judge's own folder watcher saw at most 1 raw file, and 0 at the end`
  - **Final line:** `M11 ACCEPTANCE: PASS (13/13 checks)`, then `RUNTIME LOG: <path>`.

#### M12 — Extended Access Adapter (`modules/M12_extended_access_adapter/`, package `m12_extended_access`)

**Status:** optional, ready-for-agent (risk R-10 decided on 2026-12-08). M12 is fully inactive unless `config/extended_sources_config.yaml` exists, has `enabled: true`, and lists at least one source with `enabled: true` and a non-empty `base_url` that contains no `<` (the shipped placeholders count as empty). Otherwise M15 injects `NoExtendedAccess`, and no browser starts, no health check runs and no selector file is read.

- **Responsibility:** Implements M11's `ExtendedAccessPort` with a pattern-agnostic, selector-driven Playwright step engine, startup endpoint health rotation, and Visible Browser Handoff for operator-configured endpoints, returning only download links and session headers without writing files.
- **Depends On:** M02, M11 (runtime library: playwright).
- **Input Contract:**
  - **Calls:** `AcquisitionTarget` (from M11) and an `OperatorHandoff` Protocol: `request(notice: HandoffNotice) -> HandoffDecision`.
  - **Handoff models:**
    - `HandoffNotice(handoff_id: str, canonical_id: CanonicalSourceId, title: str, page_url: str, instruction: str, timeout_seconds: int)`
    - `HandoffDecision(action: Literal["done", "skip", "timed_out"])`
  - **Config models** (matching the shipped YAML schemas; extra keys forbidden):
    - `RequestDelayRange(min: float, max: float)`
    - `ExtendedSourceEntry(enabled: bool, adapter: str, base_url: str, fallback_urls: tuple[str, ...] = (), supported_identifiers: tuple[Literal["doi", "isbn", "title"], ...])`
    - `ExtendedSourcesConfig(schema_version: str, enabled: bool, request_delay_seconds: RequestDelayRange, health_check_timeout_seconds: int, human_handoff_timeout_seconds: int, mirrors_file: str = "config/extended_sources_mirrors.txt", sources: dict[str, ExtendedSourceEntry])` (`mirrors_file` must resolve inside `config/`; when absent, `PortablePaths.extended_sources_mirrors_file` is used)
    - `AdapterSelectors(download_link: str, search_input: str | None = None, submit_button: str | None = None, result_items: str | None = None, mirror_links: str | None = None, challenge_indicators: tuple[str, ...] = ())`
    - `SelectorManifest(version: str, adapters: dict[str, AdapterSelectors])` (`selectors.local.yaml` is deep-merged over `selectors.yaml` key by key before validation)
- **Output Contract:**
  - **Entry functions:**
    - `api.is_configured(context: RuntimeContext) -> bool`: reads only `extended_sources_config.yaml` and applies the activation rule in the status line
    - `api.build_extended_access(context: RuntimeContext, handoff: OperatorHandoff, execution_mode: ExecutionMode, health: tuple[EndpointHealthReport, ...]) -> ExtendedAccessPort`: each source starts at its report's `active_url`, and sources reported `degraded_unavailable` or `invalid_selectors` are not tried
    - `api.check_endpoints(context: RuntimeContext) -> tuple[EndpointHealthReport, ...]`
    - `api.install_browser(context: RuntimeContext) -> InstallReport`
  - **Report models:**
    - `EndpointHealthReport(source_name: str, configured_url: str | None = None, active_url: str | None = None, status: Literal["skipped_unconfigured", "healthy", "rotated_healthy", "degraded_unavailable", "invalid_selectors"], http_status: int | None = None, warning_message: str | None = None)`
    - `InstallReport(ok: bool, detail: str)`
  - **Commands:** `rag-forge-m12 install-browser`, `demo-handoff` and `self-test`.
- **Rules:**
  - **Pattern-agnostic data.** Only `selectors.yaml` (and `selectors.local.yaml`) holds page-pattern rules (`academic_portal` and `aggregated_library` are neutral starting defaults the operator may replace, extend or remove); adding a pattern needs only YAML and config edits. M12 returns a link and session headers, never writes `.staging/`, uses standard Playwright with jittered delays, and in Full-Auto Mode never waits (returns `handoff_deferred`).
  - **Endpoint choice:**
    - A source is tried when the target has one of its `supported_identifiers`.
    - Matching sources are tried in the order listed under `sources:`.
    - For each source: `base_url`, then its `fallback_urls`, then the URLs in `mirrors_file` in file order.
  - **Health probe.** `check_endpoints` opens each URL in that order with Playwright `goto` and `health_check_timeout_seconds`. An HTTP status of 400 or more, or a timeout, moves to the next URL with the warning "Check config/extended_sources_config.yaml". The first URL that answers becomes `active_url` (`healthy` when it is `base_url`, otherwise `rotated_healthy`).
  - **Failures.** A navigation error, a timeout or a missing `download_link` match is one failure of that URL. After 3 consecutive failures, the URL is skipped for the rest of the run and the next URL in order is used.
  - **Identifier.** The identifier typed into `search_input` is the first one, in the order of the source's `supported_identifiers`, that the target has: `doi` is `target.doi`, `isbn` is `target.isbn` and `title` is `target.title`.
  - **Step engine** (selectors from `adapters.<adapter>`; a step whose selector key is absent is skipped):
    1. Open the endpoint URL and wait for the page to load.
    2. `search_input`: fill it with the identifier, then click `submit_button` when present, else press Enter.
    3. `result_items`: open the first match's link.
    4. `mirror_links`: open the first match's link.
    5. `download_link` (required): return the first match's `href`, or its `src` when it has no `href` (iframe and embed elements), resolved against the page URL, as `resolved_url`. Return the browser's cookies for that URL (`context.cookies([resolved_url])`) as `SessionCookie`s, plus the browser's `User-Agent` and the page URL as `Referer`.
  - **Challenges.** After every navigation, when any `challenge_indicators` selector matches:
    - in Full-Auto Mode the result is `handoff_deferred`;
    - in Review-Plan Mode `handoff.request` is called, and the implementer of `OperatorHandoff` enforces `timeout_seconds`. `done` re-checks the indicators and continues from the current step; `skip` gives `unavailable`; `timed_out` gives `handoff_deferred`.
  - **Browser mode.** Chromium runs headless in Full-Auto Mode and visible (headed) in Review-Plan Mode, so the operator sees the very page that needs them.
  - **Selector validation.** `check_endpoints` marks a source `invalid_selectors`, and never opens it, when its adapter is missing (warning "selectors.yaml: adapter <name> not found") or has no `download_link` (warning "selectors.yaml: adapter <name> has no download_link").
  - **Browser installation.** `install_browser` runs `sys.executable -m playwright install chromium` with `PLAYWRIGHT_BROWSERS_PATH=paths.browsers_dir` set in that subprocess's environment. The download is a few hundred MB.
  - **No addresses.** `src/` contains no `http://` or `https://` string.
- **Acceptance:**
  - **Command:** run `run.bat m12 install-browser` once, then `run.bat verify M12`.
  - **Checks (11):**
    1. `[PASS] With no endpoint address filled in, the step is skipped as not configured, no browser starts and no selector file is read`
    2. `[PASS] An endpoint answering 503 gives the warning "Check config/extended_sources_config.yaml" and switches to the backup address`
    3. `[PASS] On the test DOI portal, the default "academic_portal" steps find the download link and hand it to the staging guard`
    4. `[PASS] A new page pattern added only in the test selector files (search box, result list, mirror list, download link) works without any code change`
    5. `[PASS] A selector block without a download link is refused with "selectors.yaml: adapter test_pattern has no download_link"`
    6. `[PASS] A sign-in page in Full-Auto Mode defers the source for the operator, and the build goes on`
    7. `[PASS] In Review-Plan Mode, an operator who does not answer within 3 seconds (test setting) is treated as no answer, and the source is deferred`
    8. `[PASS] An endpoint that fails 3 times in a row is skipped for the rest of the run`
    9. `[PASS] The module's code contains 0 web addresses`
    10. `[PASS] All automated tests of this module passed`
    11. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M12 ACCEPTANCE: PASS (11/11 checks)`, then `RUNTIME LOG: <path>`.
  - **Manual check:** run `run.bat m12 demo-handoff`. A visible browser opens a test sign-in page. After you click Sign in, the console prints `Resumed after operator action` (this line is not counted in the checks).

#### M13 — Content Extractor, OCR and Chunker (`modules/M13_content_extractor_ocr_and_chunker/`, package `m13_content_extractor`)

- **Responsibility:** Issues the deterministic Integrity Verdict and extracts PDF, EPUB, web HTML, Markdown and text into heading-aware chunks with per-script RapidOCR inside a killable child process.
- **Depends On:** M02 (runtime libraries: pypdfium2, selectolax, markdownify, trafilatura, rapidocr, onnxruntime, httpx).
- **Input Contract:** `ExtractionRequest(canonical_id: CanonicalSourceId, file_path: Path, declared_content_type: str | None = None, source_title: str, source_kind: SourceKind, source_url: str | None = None, language_hint: LanguageCode | None = None, hint_from_record: bool = False)`; an injected `token_counter: Callable[[str], int]`; settings section `extraction` (`ExtractionSettings`).
- **Output Contract:**
  - **Entry functions:**
    - `api.extract(context: RuntimeContext, request: ExtractionRequest, token_counter: Callable[[str], int]) -> ExtractionOutcome`
    - `api.fetch_ocr_models(context: RuntimeContext, scripts: frozenset[ScriptName]) -> OcrModelReport`
    - `api.ocr_model_status(context: RuntimeContext, scripts: frozenset[ScriptName]) -> OcrModelReport`: read-only, never downloads
    - `api.check_ocr_runtime() -> OcrRuntimeStatus`: read-only probe verifying the OCR engine and system libraries (such as `libGL` on Linux) can load
  - **OCR status models:**
    - `OcrModelReport(installed: tuple[ScriptName, ...], not_installed: tuple[ScriptName, ...], unavailable: tuple[ScriptName, ...])`, where `unavailable` means no model exists for that system
    - `OcrRuntimeStatus(ok: bool, detail: str | None = None)`
  - **Verdict:**
    - `type VerdictCode = Literal["VALID_EMBEDDED_TEXT", "VALID_OCR_TEXT", "REJECTED_CORRUPT_FILE", "REJECTED_HTML_ERROR_PAGE", "REJECTED_EMPTY_OR_STUB", "REJECTED_TOO_LARGE", "REJECTED_EXTRACTION_TIMEOUT"]`
    - `IntegrityVerdict(passed: bool, verdict_code: VerdictCode, detected_format: Literal["pdf", "epub", "html", "markdown", "text", "unknown"], page_count: int, ocr_page_count: int, extracted_char_count: int, detail: str | None = None)`
  - **Chunks:** `ExtractedChunk(chunk_id: str, canonical_id: CanonicalSourceId, chunk_index: int, heading_path: tuple[str, ...], page_start: int | None, page_end: int | None, token_count: int, markdown_text: str)`.
  - **Outcome:** `ExtractionOutcome(canonical_id: CanonicalSourceId, verdict: IntegrityVerdict, full_markdown: str | None = None, chunks: tuple[ExtractedChunk, ...] = (), linked_documents: tuple[str, ...] = ())`.
  - **Commands:** `rag-forge-m13 fetch-ocr-models [script ...]` (with no argument it fetches every writing system that has a model) and `self-test`.
  - **Settings model:** `ExtractionSettings`.
- **Rules:**
  - **Child process.** It is started with `multiprocessing.get_context("spawn")` on every OS. It returns only plain data (Markdown, page spans, counts). Only the parent logs and chunks.
  - **Verdict, in this order:**
    1. `REJECTED_TOO_LARGE`: more than `max_pages` pages, or an EPUB whose unpacked size exceeds `max_unpacked_bytes`.
    2. `REJECTED_HTML_ERROR_PAGE`: a file declared or named as PDF or EPUB whose first bytes are HTML.
    3. `REJECTED_CORRUPT_FILE`, any of:
       - the format is unknown (the magic bytes are not PDF, EPUB/zip or HTML, and the bytes are not strict UTF-8 without NUL bytes);
       - a PDF lacks `startxref`, or lacks `%%EOF` within its last 1,024 bytes;
       - the parser fails.
    4. `REJECTED_EXTRACTION_TIMEOUT`: the child passes `timeout_seconds`.
    5. `REJECTED_EMPTY_OR_STUB`: fewer than `min_chars_per_page` characters per page on average after OCR. For HTML, Markdown and text, one page is 3,000 characters. `detail` names the cause when one is known: "no text recognition model for the <script> writing system", or "no readable text (the page may need JavaScript)".
    6. `VALID_OCR_TEXT` when at least one page needed OCR; otherwise `VALID_EMBEDDED_TEXT`.
  - **Formats:**
    - **PDF:** text through pypdfium2. Headings come from the document outline (`get_toc()`), and pages without an outline entry stay under the last heading.
    - **OCR:** a page with fewer than `ocr_min_page_chars` characters is rendered and read by RapidOCR with the shared PP-OCR detection model and a recognition model chosen this way: with `hint_from_record`, the model for `LANGUAGE_SCRIPT[language_hint]`; with a hint from the query only, the first OCR page is read with that model and with the `ocr_default_script` model, and the one that reads more characters is used for the rest of the document; with no hint, the `ocr_default_script` model. Japanese (`kana`) uses the PP-OCRv5 Chinese and Japanese model.
      - Ticket 13's first task records, per writing system, the ONNX recognition model, its dictionary, URL and SHA-256 (PP-OCRv5 where one exists, else PP-OCRv3), and which systems have none (Bengali and Ethiopic may have none). It also checks each Latin-script language's letters (for example Vietnamese stacked marks, Yoruba ẹ ọ ṣ, Hausa ɓ ɗ ƙ) against the Latin dictionary, and a language whose letters are missing is treated as having no model.
      - A scanned page whose system has no installed model counts as empty, and `detail` names the system.
      - `fetch_ocr_models` downloads only the requested systems into `paths.models_dir/rapidocr/<script>/`.
    - **EPUB:** read with `zipfile`. selectolax parses `META-INF/container.xml` and the OPF, and the spine gives the reading order.
    - **HTML and XHTML (not inside an EPUB):**
      1. selectolax collects links whose path ends in `.pdf`, `.epub` or `.txt`, makes relative ones absolute against `source_url` (dropping them when there is none), removes duplicates, and keeps the first `max_linked_documents` in document order as `linked_documents`.
      2. trafilatura (`output_format="markdown"`, comments off, tables on) extracts the main content.
      3. When trafilatura returns nothing, selectolax removes `script`, `style`, `nav`, `header` and `footer` and keeps `main` or `article` when present, and markdownify, with `heading_style="ATX"`, turns the rest into Markdown. EPUB chapters always use this path.
  - **Chunking.** Chunks never cross a heading, are at most `max_chunk_tokens` long, and overlap by `chunk_overlap_tokens`. Split points are tried in this order: paragraph breaks, sentence ends (`.` `!` `?` `。` `！` `？` `।` `॥` `؟` `۔` `።`), then single characters, so text without spaces is cut correctly.
- **Acceptance:**
  - **Command:** run `run.bat m13 fetch-ocr-models` once (it needs internet), then `run.bat verify M13`. It uses 16 bundled sample files: one check per file, plus one check covering all chunks.
  - **Checks (19):**
    1. `[PASS] Clean PDF: accepted, text read directly, 3 pages, its 3 chapter headings kept`
    2. `[PASS] Scanned Portuguese page: accepted after text recognition (OCR); "ação" and "informação" read correctly`
    3. `[PASS] Scanned Russian page: accepted after text recognition with the Cyrillic model; "информация" read correctly`
    4. `[PASS] Scanned Chinese page: accepted after text recognition with the Chinese model; "信息检索" read correctly`
    5. `[PASS] Scanned page in a writing system with no installed recognition model (test setting): rejected as empty, with a reason naming the writing system`
    6. `[PASS] EPUB book: accepted, chapters in reading order, headings kept`
    7. `[PASS] Web page: accepted, main text kept, menus, cookie banner and scripts removed, its 2 linked PDF files listed`
    8. `[PASS] Japanese text without spaces: accepted and cut at sentence ends`
    9. `[PASS] Markdown file: accepted, headings kept`
    10. `[PASS] Plain text file: accepted`
    11. `[PASS] Login page saved as .pdf: rejected as a web error page, 0 text pieces`
    12. `[PASS] File of random bytes: rejected as corrupt`
    13. `[PASS] PDF cut off halfway: rejected as corrupt`
    14. `[PASS] Empty 2-page PDF: rejected as empty`
    15. `[PASS] Deliberately slow file: stopped after 2 seconds (test setting), rejected as too slow, and the file could be deleted at once`
    16. `[PASS] EPUB that unpacks to more than the size limit: rejected as too large`
    17. `[PASS] Every text piece is at most 480 tokens and records its page numbers and section headings`
    18. `[PASS] All automated tests of this module passed`
    19. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M13 ACCEPTANCE: PASS (19/19 checks)`, then `RUNTIME LOG: <path>`.

#### M14 — Knowledge Pack Store (`modules/M14_knowledge_pack_store/`, package `m14_knowledge_store`)

- **Responsibility:** Sole writer of `knowledge-bases/`, persisting committed sources and outcomes transactionally in single-file SQLite (`FTS5` + `sqlite-vec`), regenerating Markdown/JSONL/manifest exports, and serving Hybrid Retrieval.
- **Depends On:** M02, M04 (runtime library: sqlite-vec).
- **Input Contract:**
  - **Open request:** `PackOpenRequest(topic_slug: str, canonical_title: str, brief_hash: str, execution_mode: ExecutionMode = "full_auto")` (persists `execution_mode` in `pack_meta` so `resume` knows the pack's mode).
  - **Records:**
    - `ChunkInput(chunk_index: int, heading_path: tuple[str, ...], page_start: int | None, page_end: int | None, text: str)`
    - `SourceCommitRecord(canonical_id: CanonicalSourceId, title: str, authors: tuple[str, ...], publication_year: int | None, doi: str | None, isbn: str | None, arxiv_id: str | None, license_label: str | None, source_kind: SourceKind, acquisition_channel: Literal["open_link", "open_access_locator", "extended_access"], resolved_url: str, sha256_hex: str, byte_size: int, verdict_code: Literal["VALID_EMBEDDED_TEXT", "VALID_OCR_TEXT"], language: LanguageCode | None, linked_documents: tuple[str, ...], full_markdown: str, chunks: tuple[ChunkInput, ...])`
    - `SourceOutcomeRecord(canonical_id: CanonicalSourceId, title: str, authors: tuple[str, ...], source_kind: SourceKind, outcome: Literal["rejected", "skipped_unavailable", "deferred_human", "failed"], reason_code: str, detail: str, publication_year: int | None = None, doi: str | None = None, isbn: str | None = None, arxiv_id: str | None = None, license_label: str | None = None, language: LanguageCode | None = None, acquisition_channel: Literal["open_link", "open_access_locator", "extended_access"] | None = None, resolved_url: str | None = None, sha256_hex: str | None = None, byte_size: int | None = None, verdict_code: str | None = None)`
  - **Query:** `HybridQueryRequest(query_text: str, top_k: int | None = None)` (`None` means `default_top_k`; larger values are capped at `max_top_k`).
  - **Settings:** section `retrieval` (`RetrievalSettings`).
- **Output Contract:**
  - **Entry functions:**
    - `api.pack_exists(context: RuntimeContext, topic_slug: str) -> bool`
    - `api.open_pack_writer(context: RuntimeContext, request: PackOpenRequest, engine: EmbeddingEngine) -> AbstractContextManager[PackWriter]`
    - `api.delete_pack(context: RuntimeContext, topic_slug: str) -> None`: `demo-` slugs only, otherwise `PackDeleteRefused`
    - `api.open_pack_reader(context: RuntimeContext, topic_slug: str, engine_factory: Callable[[str, int], EmbeddingEngine | None]) -> PackReader`
    - `api.default_engine_factory(context: RuntimeContext) -> Callable[[str, int], EmbeddingEngine | None]`: wraps M04 `build_engine`
    - `api.list_packs(context: RuntimeContext) -> tuple[PackSummary, ...]`
    - `api.check_sqlite_capabilities() -> SqliteCapabilities`: read-only probe over an in-memory SQLite connection using `connection.py`
    - `api.write_sample_pack(context: RuntimeContext, topic_slug: str) -> PackSummary`: 3 committed sources and 1 rejected, built with M04's fake engine, for the M14, M15 and M18 self-tests
  - **`PackWriter` (`Protocol`):**
    - `committed_ids() -> frozenset[CanonicalSourceId]`
    - `recorded_outcomes() -> tuple[OutcomeSummary, ...]`
    - `commit_source(record: SourceCommitRecord) -> CommitReceipt`
    - `record_outcome(record: SourceOutcomeRecord) -> None`
    - `save_plan_text(text: str) -> None` and `load_plan_text() -> str | None`
    - `seal() -> None`: regenerates every export (writing each to a temporary file and renaming it into place) and records `sealed_utc`
  - **`PackReader` (`Protocol`, read-only):**
    - `search(request: HybridQueryRequest) -> HybridQueryResponse`
    - `list_sources() -> tuple[SourceSummary, ...]`
    - `get_source_markdown(canonical_id: CanonicalSourceId) -> str | None`
    - `get_manifest() -> ProvenanceManifest`
    - `summary() -> PackSummary`
  - **Receipts, capabilities & summaries:**
    - `CommitReceipt(canonical_id: CanonicalSourceId, chunk_count: int, corpus_file: str)`
    - `SqliteCapabilities(fts5_available: bool, vec_available: bool, detail: str | None = None)`
    - `type PackSourceOutcome = Literal["committed", "rejected", "skipped_unavailable", "deferred_human", "failed"]`
    - `PackSummary(topic_slug: str, canonical_title: str, source_count: int, chunk_count: int, embedding_model: str, execution_mode: ExecutionMode, sealed: bool)`
    - `SourceSummary(canonical_id: CanonicalSourceId, title: str, outcome: PackSourceOutcome, chunk_count: int)`
    - `OutcomeSummary(canonical_id: CanonicalSourceId, outcome: PackSourceOutcome)`
  - **Manifest & export models:**
    - `ProvenanceCounts(committed: int, rejected: int, skipped_unavailable: int, deferred_human: int, failed: int)`
    - `ProvenanceSourceEntry(canonical_id: CanonicalSourceId, title: str, authors: tuple[str, ...], publication_year: int | None, doi: str | None, isbn: str | None, arxiv_id: str | None, license_label: str | None, source_kind: SourceKind, language: LanguageCode | None, outcome: PackSourceOutcome, reason_code: str | None, acquisition_channel: Literal["open_link", "open_access_locator", "extended_access"] | None, resolved_url: str | None, sha256_hex: str | None, byte_size: int | None, verdict_code: str | None, chunk_count: int, corpus_file: str | None, recorded_utc: str)`
    - `ProvenanceManifest(pack_format_version: Literal["1"], topic_slug: str, canonical_title: str, brief_hash: str, embedding_model: str, embedding_dimensions: int, created_utc: str, sealed_utc: str | None, counts: ProvenanceCounts, sources: tuple[ProvenanceSourceEntry, ...])`
    - `ChunkLedgerRow(chunk_id: str, canonical_id: CanonicalSourceId, chunk_index: int, heading_path: tuple[str, ...], page_start: int | None, page_end: int | None, token_count: int, text: str)` (one JSON object per line in `chunks.jsonl`)
  - **Search results:**
    - `HybridSearchHit(chunk_id: str, canonical_id: CanonicalSourceId, source_title: str, heading_path: tuple[str, ...], page_start: int | None, score: float, keyword_rank: int | None, semantic_rank: int | None, snippet: str)`
    - `HybridQueryResponse(topic_slug: str, embedding_model: str, retrieval_mode: Literal["hybrid", "keyword_only"], hits: tuple[HybridSearchHit, ...])`
  - **Settings model:** `RetrievalSettings`.
  - **Errors:** `PackStoreUnavailable(message: str)` and `PackDeleteRefused(topic_slug: str)`.
- **Rules:**
  - **Schema** (`pack_format_version` "1"):
    - `pack_meta(key PRIMARY KEY, value)`
    - `sources(canonical_id PRIMARY KEY, ...manifest fields)`
    - `chunks(rowid INTEGER PRIMARY KEY, chunk_id UNIQUE, canonical_id, chunk_index, heading_path, page_start, page_end, token_count, text)`
    - `chunks_fts USING fts5(search_text, search_heading, tokenize="unicode61 remove_diacritics 2 categories 'L* N* Co Mn Mc'")`, whose rowid is the chunk rowid and whose columns hold `search_form(text)` and `search_form(heading_path)`. Counting combining marks as token characters keeps Devanagari, Bengali, Tamil and Thai vowel signs inside words.
    - `chunk_vectors USING vec0(embedding float[<dimensions>] distance_metric=cosine)`, keyed by the chunk rowid
    - `plan(id PRIMARY KEY CHECK (id = 1), text)`
    - `source_markdown(canonical_id PRIMARY KEY, text)`: each committed source's full Markdown, so `seal()` can regenerate the corpus; `sources` also stores `linked_documents` as a JSON array
  - **Connections.**
    - SQLite's default rollback journal with `busy_timeout = 5000`.
    - Readers open the file with `mode=ro`.
    - Extension loading lives only in `connection.py`.
    - After `seal()`, the pack folder holds `index.sqlite` with no side files.
  - **Search:**
    - **Search form.** `search_form` applies NFKC, removes Arabic short-vowel marks and tatweel (U+064B-U+0652, U+0670, U+0640), and puts a space around every character whose `char_script` is in `UNSPACED_SCRIPTS`, so Chinese, Japanese, Korean and Thai are indexed one character at a time.
    - **Keyword query.** The query is split into words at spaces. Each word passes through `search_form`. A word with no token characters left (for example `-` or `:`) is dropped, and each other word becomes one FTS5 phrase string with any `"` doubled, so a run of unspaced-script characters matches that exact sequence. The phrases are joined with `OR`. Snippets are cut from `chunks.text`, never from the search form.
    - **Candidates.** The top `candidates_per_arm` from FTS5 (bm25) and from vec0 are fused by Reciprocal Rank Fusion: `score = Σ 1 / (rrf_k + rank)`.
    - **Keyword-only mode.** `retrieval_mode` is `keyword_only` when the factory returns `None` for the pack's recorded model, when the dimensions differ, or when sqlite-vec does not load.
  - **Writer refusal.** A writer that cannot load sqlite-vec raises `PackStoreUnavailable("vector search is not available on this computer")`.
- **Acceptance:**
  - **Command:** `run.bat verify M14`. Checks 13 and 14 use a separate test-only pack built inside M14's self-test (in the temporary acceptance folder), so the shared sample pack keeps 3 saved sources and 27 text pieces.
  - **Checks (16):**
    1. `[PASS] This computer's database engine supports keyword search and meaning-based search`
    2. `[PASS] 3 sample sources saved: 3 Markdown files and 27 text pieces; the manifest lists 3 saved and 1 rejected`
    3. `[PASS] Searching "hybrid search" returns "Sample Source B" first, with its page number`
    4. `[PASS] Searching "busca híbrida" with accents and "busca hibrida" without accents gives the same first result`
    5. `[PASS] A search containing quotes, dashes and colons is answered, not refused`
    6. `[PASS] After moving the pack to another folder, the same search gives the same first result`
    7. `[PASS] A crash while saving a 4th source left nothing half-saved, and the exported files match the database`
    8. `[PASS] After the pack is finished, its database is the single file index.sqlite, with no leftover temporary files beside it`
    9. `[PASS] A pack built with a different embedding model falls back to keyword search instead of giving wrong results`
    10. `[PASS] A second program can search while a save is running`
    11. `[PASS] Every corpus file starts with its title, authors, licence and link`
    12. `[PASS] A test cookie value and the test key appear nowhere in the manifest`
    13. `[PASS] Searching "混合检索" finds the Chinese test text, "ハイブリッド" the Japanese one and "खोज" the Hindi one`
    14. `[PASS] Searching Arabic "بحث" with and without short-vowel marks gives the same first result`
    15. `[PASS] All automated tests of this module passed`
    16. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M14 ACCEPTANCE: PASS (16/16 checks)`, then `RUNTIME LOG: <path>`.

#### M15 — Pipeline Orchestrator (`modules/M15_pipeline_orchestrator/`, package `m15_pipeline`)

- **Responsibility:** Acts as the composition root wiring M02–M14 to execute sequential one-source-at-a-time builds (with reserve backfill, Topic Check, resume, cancellation, typed events and demo mode), queries, inspection, pack listing, setup and doctor provisioning.
- **Depends On:** M02, M03, M04, M05, M06, M07, M08, M09, M10, M11, M13, M14. M12 is wired later by ticket 19.
- **Input Contract:**
  - **Preset type:** `type LlmPreset = Literal["ollama_local", "openai", "gemini", "openrouter", "custom"]`.
  - **`PipelineCommand`,** a PEP 695 discriminated union (`Annotated[..., Field(discriminator="kind")]`):
    - `BuildCommand(kind: Literal["build"] = "build", prompt: str, depth_profile: DepthProfileName | None = None, execution_mode: ExecutionMode | None = None, search_languages: tuple[LanguageCode, ...] | None = None, demo: Literal["none", "standard", "handoff"] = "none")`
    - `ResumeCommand(kind: Literal["resume"] = "resume", topic_slug: str, execution_mode: ExecutionMode | None = None)` (`None` reuses the pack's stored `execution_mode`; passing `"review_plan"` resumes a Full-Auto pack in Review-Plan Mode and retries `deferred_human` sources)
    - `ConfirmPlanCommand(kind: Literal["confirm_plan"] = "confirm_plan", topic_slug: str, excluded_numbers: tuple[int, ...] = ())`
    - `QueryCommand(kind: Literal["query"] = "query", topic_slug: str, query_text: str, top_k: int | None = None)`
    - `InspectCommand(kind: Literal["inspect"] = "inspect", topic_slug: str)`
    - `ListPacksCommand(kind: Literal["list_packs"] = "list_packs")`
    - `DoctorCommand(kind: Literal["doctor"] = "doctor", provision: bool = False)`
    - `BuildDefaultsCommand(kind: Literal["build_defaults"] = "build_defaults")`
    - `ConfigureLlmCommand(kind: Literal["configure_llm"] = "configure_llm", preset: LlmPreset, base_url: str | None = None, model: str | None = None, api_key: SecretStr | None = None)`
  - **Injected:** `type EventSink = Callable[[PipelineEvent], None]` and an `OperatorPrompt` Protocol: `ask(notice: OperatorNotice) -> OperatorDecision`.
    - `OperatorNotice(handoff_id: str, title: str, page_url: str, instruction: str, timeout_seconds: int)`
    - `OperatorDecision(action: Literal["done", "skip", "timed_out"])`
  - **Settings:** section `build` (`BuildSettings`).
- **Output Contract:**
  - **Entry function:** `api.run_command(context: RuntimeContext, command: PipelineCommand, sink: EventSink, prompt: OperatorPrompt) -> PipelineResult`.
  - **`PipelineEvent`,** a PEP 695 discriminated union (`Annotated[..., Field(discriminator="kind")]`). Every variant carries `run_id: RunId`, `job_id: str | None`, and `staging_files_active: int`:
    - `StageChanged(kind: Literal["stage_changed"] = "stage_changed", stage: Literal["plan", "harvest", "rank", "review", "download", "extract", "store", "finish"])`
    - `SourceStarted(kind: Literal["source_started"] = "source_started", number: int, total: int, title: str)`
    - `SourceFinished(kind: Literal["source_finished"] = "source_finished", number: int, title: str, outcome: Literal["committed", "rejected", "skipped_unavailable", "deferred_human", "failed"], reason_code: str | None = None)`
    - `ReviewReady(kind: Literal["review_ready"] = "review_ready", plan: ReviewPlanView)`
    - `HandoffRequested(kind: Literal["handoff_requested"] = "handoff_requested", notice: OperatorNotice)`
    - `HandoffDeferred(kind: Literal["handoff_deferred"] = "handoff_deferred", title: str)`
    - `WarningRaised(kind: Literal["warning_raised"] = "warning_raised", message: str)`: shown by M16 and M17, for example an extended endpoint's health warning (ticket 19)
    - `RunFinished(kind: Literal["run_finished"] = "run_finished", summary: BuildSummary)`
  - **Views:**
    - `ReviewItem(number: int, title: str, role: Literal["primary", "reserve"], included: bool, semantic_score: float)`
    - `ReviewPlanView(topic_slug: str, items: tuple[ReviewItem, ...])`
    - `PackSummaryView(topic_slug: str, canonical_title: str, source_count: int, chunk_count: int, embedding_model: str, execution_mode: ExecutionMode, sealed: bool)`
    - `SourceView(canonical_id: CanonicalSourceId, title: str, outcome: Literal["committed", "rejected", "skipped_unavailable", "deferred_human", "failed"], chunk_count: int)`
  - **`PipelineResult`,** a PEP 695 union (`type PipelineResult = BuildSummary | QueryResult | InspectResult | ListPacksResult | DoctorReport | SetupResult | BuildDefaults`):
    - `BuildSummary(run_id: RunId, job_id: str | None, topic_slug: str, status: Literal["completed", "paused_for_review", "partial_with_errors", "cancelled", "failed"], knowledge_pack_relpath: str, sources_planned: int, sources_committed: int, sources_rejected: int, sources_skipped_unavailable: int, sources_deferred_human: int, sources_failed: int, sources_skipped_already_committed: int, failure_message: str | None = None, runtime_log_relpath: str)`
    - `QueryHit(number: int, title: str, heading_path: tuple[str, ...], page_start: int | None, score: float, snippet: str)`
    - `QueryResult(topic_slug: str, retrieval_mode: Literal["hybrid", "keyword_only"], hits: tuple[QueryHit, ...])`
    - `InspectResult(summary: PackSummaryView, sources: tuple[SourceView, ...])`
    - `ListPacksResult(packs: tuple[PackSummaryView, ...])`
    - `DoctorCheck(name: Literal["python_runtime", "sqlite_fulltext", "sqlite_vector", "embedding_model", "ocr_models", "ai_service", "staging_empty"], ok: bool, detail: str)`
    - `DoctorReport(checks: tuple[DoctorCheck, ...])`
    - `SetupResult(saved: bool, ai_service_reachable: bool)`
    - `BuildDefaults(search_languages: tuple[LanguageCode, ...], depth_profile: DepthProfileName, execution_mode: ExecutionMode)`, read from M05's `BriefSettings` and M15's `build` section
  - **Settings model:** `BuildSettings`.
- **Rules:**
  - **Per-source sequence:**
    1. Enter `StagingGuard.acquire(target)`.
    2. M13 extracts the leased file, using `engine.count_tokens`.
    3. Topic check: embed the plan's `canonical_title` plus `core_themes` (query, persisted in `AcquisitionPlan` so it works identically after pause or resume) and the first 3 chunks (passage). If `engine.relevance` of the cosine between the query vector and the mean passage vector is below `min_topic_similarity`, the source is rejected with `REJECTED_OFF_TOPIC`. For a source whose `PlannedSourceItem.language` is in `topic_check_skip_languages`, the check is skipped and logged as `topic_check_skipped`. Ticket 15's first task measures the relevance of the fixture pairs of checks 6 and 7 with the real model, records them in its agent log, and sets the `min_topic_similarity` default midway between the off-topic value and the lowest on-topic value.
    4. M14 commits the source or records its outcome, using the Source outcome mapping.
    5. Leave the guard; the raw file is deleted.
    6. Check `context.cancel`.
  - **Lease scope.** The lease covers steps 2-4. Resume starts from `committed_ids()` and `recorded_outcomes()`.
  - **Conversions:**
    - The brief's `query_sets` and `harvest.max_candidates_per_provider_language` become `HarvestQuery`, one `LanguageQueries` per `LocalizedQuerySet`.
    - `PlannedSourceItem` becomes `AcquisitionTarget`, with each `DownloadLink` becoming a `TargetLink`. Its `source_kind`, `language` and `language_from_record` become the `ExtractionRequest`'s `source_kind`, `language_hint` and `hint_from_record`, and `StagedArtifact.resolved_url` becomes its `source_url`.
    - `StagedArtifact`, `ExtractionOutcome` (including `linked_documents`) and plan metadata (including `language`) become `SourceCommitRecord`.
    - The other outcomes (including bibliographic fields and `language` from `PlannedSourceItem`) become `SourceOutcomeRecord`.
    - M11's `DestinationPolicy` carries M06's `user_agent` and, in demo builds, the demo file server's port.
  - **Status rules:**
    - `completed`: the build ended because the budget was met or no included item was left, and no source ended `failed`.
    - `partial_with_errors`: the same end, with at least one `failed` source.
    - `cancelled`: the cancel token was set.
    - `failed`: planning, harvest or ranking produced no plan, or `StagingDeleteFailed` or `BuildFolderBusy` stopped the build. `failure_message` says which.
    - `paused_for_review`: Review-Plan Mode is waiting for `ConfirmPlanCommand`.
  - **Existing packs.** A `BuildCommand` whose slug already has a pack is refused with "This pack already exists. Use resume to continue it." Demo builds use the slug `demo-<slug>` and replace any earlier demo pack with that name.
  - **Deferred sources.** A `ResumeCommand` running in `review_plan` mode (either saved on the pack or passed via `execution_mode="review_plan"`, including on a pack originally built in Full-Auto Mode) retries `deferred_human` sources and calls `OperatorPrompt`.
  - **Demo kit** (shipped in `src/m15_pipeline/demo/`, because `--demo` runs in the real app):
    - **Sources:** 6 packaged candidates, with budget 5 primary and 1 reserve. Item 4 is an HTML login page saved as `.pdf`, and item 6 is the reserve.
    - **Adapters:** `FakeLlmGateway` with JSON answers for M05's `BriefDraft` (call 1) and M10's `ScoreBatch` (one per shortlist batch), in that call order, which fix the ranking; and `FakeEmbeddingEngine`.
    - **Files:** a loopback file server started by M15, whose port goes into `DestinationPolicy`. When `ConfirmPlanCommand` or `ResumeCommand` runs on any `demo-` slug in a new process, M15 automatically re-attaches the demo kit (`FakeEmbeddingEngine`, a fresh loopback file server, and demo URLs re-bound to the active loopback port).
    - **`handoff` demo:** 2 sources, where source 2 is served through a demo `ExtendedAccessPort` that needs the operator.
  - **Provisioning and health checks.** `DoctorCommand(provision=True)` runs M04 `fetch_model` and M13 `fetch_ocr_models` for the writing systems of `brief.search_languages`. `DoctorCommand` checks `sqlite_fulltext` and `sqlite_vector` through M14's `check_sqlite_capabilities()`, `ai_service` (and `ConfigureLlmCommand`'s `ai_service_reachable`) through M03's `LlmGateway.ping()`, and OCR runtime libraries (`libGL` on Linux) through M13's `check_ocr_runtime()`. Each `DoctorCheck` reports OK or MISSING with a fix, for example "Linux: install libgl1". The `ocr_models` check uses `ocr_model_status` and lists the writing systems not installed and those with no model.
  - **LLM presets:**

  | Preset | Base URL | Model |
  |---|---|---|
  | `ollama_local` | `http://127.0.0.1:11434/v1` | `qwen2.5:14b` |
  | `openai` | `https://api.openai.com/v1` | entered by the operator |
  | `gemini` | `https://generativelanguage.googleapis.com/v1beta/openai/` | entered by the operator |
  | `openrouter` | `https://openrouter.ai/api/v1` | entered by the operator |
  | `custom` | entered by the operator | entered by the operator |

  `ConfigureLlmCommand` writes the M03 `llm` section and the secret through M02.
- **Acceptance:**
  - **Command:** `run.bat verify M15`. It runs the demo kit, plus two checks with the real embedding model.
  - **Checks (16):**
    1. `[PASS] Full-Auto demo build finished: 5 saved, 1 rejected (web login page), status completed`
    2. `[PASS] The reserve source replaced the rejected one`
    3. `[PASS] Review-Plan demo build paused with 6 sources; after unticking 2, only 4 were downloaded (3 saved, 1 rejected)`
    4. `[PASS] The build was stopped after 2 sources were saved; the resumed build skipped those 2, processed the remaining 4 (3 saved, 1 rejected), and saved no source twice`
    5. `[PASS] Cancelling during the 3rd source ended the build as cancelled, with 2 saved and no raw file left`
    6. `[PASS] With the real embedding model, a cooking text is rejected as off-topic and a RAG paper is accepted`
    7. `[PASS] With the real embedding model, a Japanese paper about retrieval-augmented generation is accepted for an English brief`
    8. `[PASS] Building a pack that already exists is refused with "This pack already exists. Use resume to continue it."`
    9. `[PASS] In the sign-in demo, Full-Auto defers the source that needs the operator and lists it at the end`
    10. `[PASS] In the sign-in demo with Review-Plan Mode, the operator prompt is shown, and after "done" the source is saved`
    11. `[PASS] The run log contains events from every step: plan, harvest, rank, download, extract, store`
    12. `[PASS] Searching the demo pack for "hybrid search" returns at least 1 result with title and page`
    13. `[PASS] The health check lists 7 requirements, each marked OK or MISSING`
    14. `[PASS] All automated tests of this module passed`
    15. `[PASS] The run log has entries from this module and does not contain the test key`
    16. `[PASS] The judge's own folder watcher saw at most 1 raw file, and 0 at the end`
  - **Final line:** `M15 ACCEPTANCE: PASS (16/16 checks)`, then `RUNTIME LOG: <path>`.

#### M16 — Headless CLI (`modules/M16_headless_cli/`, package `m16_cli`)

- **Responsibility:** Provides the `rag-forge` command-line interface translating CLI arguments into M15 `PipelineCommand`s, rendering pipeline events to the console, and prompting in the terminal for Visible Browser Handoff.
- **Depends On:** M02, M15.
- **Input Contract:** `argv: Sequence[str]` parsed into these subcommands:
  - `rag-forge init`: asks for the AI preset, the model and the key
  - `rag-forge build --prompt "<text>" [--depth quick|standard|deep|mariana_deep] [--mode full_auto|review_plan] [--languages en,ja,ru] [--demo standard|handoff]`
  - `rag-forge resume <topic-slug> [--mode full_auto|review_plan]`
  - `rag-forge confirm <topic-slug> [--uncheck 2,5]`
  - `rag-forge query <topic-slug> "<text>" [--top-k 8]`
  - `rag-forge inspect <topic-slug>`
  - `rag-forge doctor [--provision]`
- **Output Contract:**
  - **Entry functions:** `api.run_cli(argv: Sequence[str]) -> Literal[0, 1]` and `api.main() -> None` (serves both `rag-forge` and `rag-forge-m16`).
  - **Output:** one console line per event, then the `PipelineResult` as numbered text. A `WarningRaised` event prints `WARNING: <message>`. The last line is `status: <status>`.
  - **Exit codes (`Literal[0, 1]`):** `0` for `completed` or `paused_for_review`, `1` otherwise.
- **Rules:**
  - **Terminal handoff.** The prompt waits for Enter (`done`) or `s` then Enter (`skip`) until `timeout_seconds`, then returns `timed_out`.
  - **Key entry.** The key is read with `getpass` and never echoed.
  - **Invalid depth.** An invalid `--depth` prints "depth must be quick, standard, deep or mariana_deep".
  - **Languages.** `--languages` takes comma-separated codes from `SUPPORTED_LANGUAGES`. An unknown code prints "unknown language code: <code>".
- **Acceptance:**
  - **Command:** `run.bat verify M16`.
  - **Checks (10):**
    1. `[PASS] "build --demo standard" printed one line per source and ended with "status: completed"`
    2. `[PASS] "build --demo standard --mode review_plan" printed 6 numbered sources and stopped; "confirm --uncheck 2,5" downloaded only 4`
    3. `[PASS] A search of the demo pack for 'hybrid search' printed numbered results with title and page`
    4. `[PASS] "init" with test answers saved the settings and never printed the API key`
    5. `[PASS] "doctor" printed one OK or MISSING line for each of the 7 requirements`
    6. `[PASS] In the sign-in demo, the terminal asked for the operator, and pressing Enter continued the build`
    7. `[PASS] "build" with the depth "huge" is refused with "depth must be quick, standard, deep or mariana_deep"`
    8. `[PASS] "build" with the language "xx" is refused with "unknown language code: xx"`
    9. `[PASS] All automated tests of this module passed`
    10. `[PASS] The run log has entries from this module and does not contain the test key`
  - **Final line:** `M16 ACCEPTANCE: PASS (10/10 checks)`, then `RUNTIME LOG: <path>`.
  - **Manual check:** run `run.bat build --demo standard --prompt "Offline Hybrid RAG" --depth quick`. One line appears per source, and the last line reads `status: completed`.

#### M17 — Local Web UI (`modules/M17_local_web_ui/`, package `m17_web_ui`)

- **Responsibility:** Serves a loopback-only FastAPI and zero-build static HTML/JS/CSS interface over M15 with live SSE progress, setup, Review-Plan toggling, resume, cancellation, Visible Browser Handoff and search.
- **Depends On:** M02, M15 (runtime libraries: fastapi, uvicorn, sse-starlette, anyio).
- **Input Contract:**
  - **Payloads:**
    - `WebStartBuildPayload(prompt: str, depth_profile: DepthProfileName | None = None, execution_mode: ExecutionMode | None = None, search_languages: tuple[LanguageCode, ...] | None = None, demo: Literal["none", "standard", "handoff"] = "none")`. The build form shows the Search Languages as checkboxes, prefilled from `GET /api/build-defaults` (M15's `BuildDefaultsCommand`).
    - `WebResumeBuildPayload(execution_mode: ExecutionMode | None = None)`
    - `WebConfirmPlanPayload(excluded_numbers: tuple[int, ...] = ())`
    - `WebHandoffDecision(action: Literal["done", "skip"])`
    - `WebSetupPayload(preset: LlmPreset, base_url: str | None = None, model: str | None = None, api_key: SecretStr | None = None)`
    - `WebSearchPayload(topic_slug: str, query_text: str, top_k: int | None = None)`
  - **Routes:**
    - `GET /` (static files)
    - `GET /api/packs` (calls M15 `ListPacksCommand`, returns `ListPacksResult` JSON)
    - `GET /api/build-defaults` (calls M15 `BuildDefaultsCommand`, returns `BuildDefaults` JSON)
    - `POST /api/setup` (calls M15 `ConfigureLlmCommand`, returns `SetupResult` JSON)
    - `POST /api/builds` (starts M15 `BuildCommand`, returns `WebBuildJobResponse` JSON)
    - `POST /api/builds/{topic_slug}/resume` (starts M15 `ResumeCommand`, returns `WebBuildJobResponse` JSON)
    - `GET /api/builds/{job_id}/events` (SSE stream of `PipelineEvent` JSON)
    - `POST /api/builds/{job_id}/confirm` (runs M15 `ConfirmPlanCommand`, returns `WebBuildJobResponse` JSON)
    - `POST /api/builds/{job_id}/cancel` (cancels active `CancelToken`, returns `WebBuildJobResponse` JSON)
    - `POST /api/handoffs/{handoff_id}` (delivers `WebHandoffDecision` to awaiting `OperatorPrompt`)
    - `POST /api/search` (calls M15 `QueryCommand`, returns `QueryResult` JSON)
  - **Settings:** section `web_ui` (`WebUiSettings`).
- **Output Contract:**
  - **Entry functions:**
    - `api.create_app(context: RuntimeContext) -> FastAPI`
    - `api.main() -> None` serves both `rag-forge-web` and `rag-forge-m17`
  - **Build response:** `WebBuildJobResponse(job_id: str, topic_slug: str, events_url: str, status: Literal["running", "paused_for_review", "awaiting_handoff", "completed", "cancelled", "failed"])`.
  - **Events and results:** an SSE stream of `PipelineEvent` JSON, `ListPacksResult` JSON, and search results as `QueryResult` JSON.
  - **Settings model:** `WebUiSettings`.
  - **Conflicts:** HTTP 409 with `"A build is already running"` while a build runs.
  - **Keys:** never returned.
- **Rules:**
  - **Port.** If 8765 is busy, the next `port_attempts` ports are tried, and the chosen address is printed.
  - **Per-launch token.** A random token is created at each launch. The browser is opened at `/?token=<token>`, and the page keeps it in `sessionStorage`. Every `POST` must carry header `X-RAG-Forge-Token`, and the SSE URL carries `token=`.
  - **Allowed hosts.** `TrustedHostMiddleware(allowed_hosts=["127.0.0.1", "localhost"])`.
  - **Builds.**
    - Each build runs in a worker thread with `context.for_job("build")`.
    - Events cross from the worker to the SSE endpoint through a `queue.Queue`, which the endpoint drains with `anyio.to_thread.run_sync`.
    - The worker catches every error in `jobs.py` and turns it into a `failed` status.
  - **Handoff.** The web `OperatorPrompt` waits for `POST /api/handoffs/{id}` until `timeout_seconds`.
  - **Routes.** Every route has an explicit `description=`.
- **Acceptance:**
  - **Command:** `run.bat verify M17`.
  - **Checks (12):**
    1. `[PASS] The web page opens only from this computer, not from the network`
    2. `[PASS] A demo build started from the web page showed progress for 6 sources and ended "completed"`
    3. `[PASS] Review-Plan: the plan was shown, 2 sources were unticked, and only 4 were downloaded`
    4. `[PASS] The Cancel button stopped a running demo build, which ended "cancelled"`
    5. `[PASS] A second build started while one is running is refused with "A build is already running"`
    6. `[PASS] In the sign-in demo, the web page showed the operator prompt, and clicking Done continued the build`
    7. `[PASS] A search for "hybrid search" returned at least 1 result with title and page`
    8. `[PASS] A request coming from another website was refused`
    9. `[PASS] The setup form saved the key and never sent it back`
    10. `[PASS] All automated tests of this module passed`
    11. `[PASS] The run log has entries from this module and does not contain the test key`
    12. `[PASS] The judge's own folder watcher saw at most 1 raw file, and 0 at the end`
  - **Final line:** `M17 ACCEPTANCE: PASS (12/12 checks)`, then `RUNTIME LOG: <path>`.
  - **Manual check:**
    1. Double-click `run.bat` (`run.command` on macOS). The browser opens at `http://127.0.0.1:8765` on the Setup page.
    2. Choose a hosted AI, paste the test key and click Save. "Saved" appears, and the key field shows dots.
    3. Type "Offline Hybrid RAG", pick Quick, choose Demo data and click Build. A progress bar moves, and "Raw files on disk" never shows more than 1.
    4. Tick "Review-Plan Mode" and click Build again. A checklist of 6 sources appears. Untick 2 and click Confirm. Only the 4 remaining sources are downloaded.
    5. Open the Search page and type "hybrid search". Numbered results show title and page.

#### M18 — Local MCP Query Server (`modules/M18_local_mcp_query_server/`, package `m18_mcp_server`)

- **Responsibility:** Exposes M14's read-only Knowledge Pack reader over a stdio MCP server with four slug-validated tools, file-only logging, and a client configuration printer.
- **Depends On:** M02, M14 (runtime library: mcp).
- **Input Contract:** `McpSearchPackArgs(topic_slug: str, query: str, top_k: int | None = None)`; `McpGetSourceArgs(topic_slug: str, canonical_id: CanonicalSourceId)`; `McpPackArgs(topic_slug: str)`.
- **Output Contract:**
  - **Entry functions:** `api.create_server(context: RuntimeContext) -> FastMCP` and `api.main() -> None`, which serves both `rag-forge-mcp` and `rag-forge-m18`.
  - **Commands:** `rag-forge-mcp serve` and `print-client-config`.
  - **Tools:** `list_knowledge_packs`, `search_knowledge_pack`, `get_source_document` and `get_provenance_manifest`.
  - **Models:**
    - `McpKnowledgePackEntry(topic_slug: str, source_count: int, chunk_count: int, embedding_model: str)`
    - `McpToolResult(ok: bool, tool_name: str, untrusted_content: bool, data: JsonValue, error_message: str | None = None)`
- **Rules:**
  - **Slugs.** A slug must match `^[a-z0-9-]{1,80}$` and resolve inside `knowledge-bases/`; anything else gets "invalid topic name".
  - **Reader.** Packs are opened with `open_pack_reader(context, slug, default_engine_factory(context))`.
  - **Untrusted content.** Search and document results set `untrusted_content: true`.
  - **Failures.** Errors are caught in `tools.py` and returned as `ok: false`.
  - **Client config.** `print-client-config` prints a JSON snippet whose `command` is the absolute path of `.runtime/venv`'s `rag-forge-mcp` executable, with `args: ["serve"]`, `cwd` set to the app folder, and `env` with `PYTHONUTF8=1`. It never goes through the launcher. After moving the app folder, run it again.
- **Acceptance:**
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

### Follow-up ticket 19 — Wire Extended Access into the pipeline (`ready-for-agent`, blocked by 12 and 15)

- **Changes:** M15 declares M12. When `m12 api.is_configured(context)` is true, M15:
  - builds M12's adapter with an `OperatorHandoff` that converts to and from `OperatorPrompt`;
  - runs `check_endpoints` at build start, passes the reports to `build_extended_access`, and emits each warning as a `WarningRaised` event and a log entry;
  - adds `"browser"` to the `DoctorCheck.name` literal and to the doctor checks;
  - adds `install_browser` to provisioning.

  Otherwise M15 injects `NoExtendedAccess` and never calls M12 again in that run.
- **Acceptance:**
  - **Command:** run `run.bat m12 install-browser` once (required because `provision` only installs Chromium when extended access is configured), then `run.bat verify M15`, with three more checks. Check 13 ("7 requirements") runs with the shipped example config, where extended access is not configured, so the browser is not listed there.
  - **New checks:**
    - `[PASS] With extended access configured for the test portal, a source with no open link is downloaded through it`
    - `[PASS] An unreachable extended endpoint gives the warning "Check config/extended_sources_config.yaml" and the build goes on with open sources`
    - `[PASS] The health check also lists the automation browser`
  - **Final line:** `M15 ACCEPTANCE: PASS (19/19 checks)`.
  - **Golden list:** the ticket records the new golden SHA-256. When work on ticket 19 starts (after ticket 15 is accepted), the owner copies that line into ticket 15, because the judge reads a module's hash from the ticket with the module's number.
