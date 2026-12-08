# Stage 6: Comprehension Test

**Target:** `.scratch/rag-forge/spec.md`. FeatureRange 1-76, DetailedRange 77-861.
**Reviewer:** `egm-comprehension` (direct dispatch, no document standard, no GoldfishContext; it read only the target): completed.
**Failed Reviewers:** none

# Paraphrase of FeatureRange

The document describes no existing system. It is a new build, and line 70 says no feature code exists yet. The "current state" is only the problem: a person who does not code has to triage scattered sources by hand, downloads fill the disk or fail silently, results are stuck in cloud tools, and fragile scripts break when edited.

RAG Forge is a portable Python app, managed by uv, that runs locally. It is aimed at that person. They launch it with one click and type a research topic. They pick a depth (Quick 15, Standard 40, Deep 100 or Mariana Deep 250 sources) and choose between fully automatic and a mode that pauses so they can uncheck sources.

The app works in these steps:
1. An LLM turns the prompt into a structured research brief.
2. It searches 13 free scholarly, book and community sources.
3. It removes duplicates by a canonical source identity.
4. It ranks results by embedding similarity plus LLM scoring and cuts the list to the depth budget.
5. It downloads sources strictly one at a time into a single staging slot.
6. It checks each file is a real, readable, on-topic document, extracts text (OCR for scans) and chunks it by heading.
7. It writes everything into a per-topic folder called a "Knowledge Pack" and deletes the raw file. The pack holds a SQLite keyword+vector index, Markdown files, a chunk JSONL file and a provenance manifest.

An optional plugin, configured by the user, can fetch from other portals with Playwright. No domains are written into the code, and a human steps in for logins and challenges. The app has three front ends: a CLI, a local web UI and a read-only MCP server.

Engineering rules: 13 numbered modules that may only depend on earlier modules, no comments, strict typing, two log streams, and one offline acceptance command per module. That command is meant to let the operator approve each module without reading code.

Out of scope: hardcoded shadow-library domains, anti-bot evasion, multi-user or cloud deployment, parallel downloads, and implementation during this phase.

# Paraphrase of DetailedRange

**Repository layout.** The plan gives the folder tree:
- config templates plus their git-ignored live copies
- ADRs and per-module tickets
- git-ignored runtime folders: `.staging`, `.runtime`, `knowledge-bases/<topic-slug>/`, `app-runtime-logs`
- 13 `modules/MNN_*` folders, each with `src/`, `tests/` and `agent-logs/`

**Tooling config.** The root `pyproject.toml` defines a uv workspace, a large Ruff rule set, strict Pyright and strict Mypy.

**Quality gate (M01).** M01 adds custom checks:
- `#` comment tokens in Python
- docstrings and other bare strings in Python
- comments in YAML, TOML, `.bat` and `.sh` files
- folder naming
- import direction, including a ban on importing M07 statically

`rag-forge-gate check` runs all of these plus the three linters.

**Module specs.** Each module has a one-line job, a dependency list, Pydantic input and output models, and one acceptance command with its expected output:
- M01: gate
- M02: config, portable paths, depth budgets, redaction, logging
- M03: LLM and embedding adapters
- M04: prompt to `SemanticResearchBrief`
- M05: 13 harvesters to `DiscoveredCandidate`
- M06: dedup, ranking and the `AcquisitionPlan`
- M07: extended-access resolver
- M08: single-file staging, downloader and lease
- M09: integrity verdict, extraction, OCR and chunking
- M10: pack store and hybrid search
- M11: orchestrator and CLI
- M12: FastAPI UI and launchers
- M13: MCP server

**Verification.** Each module is accepted by running its offline `uv run` command. A pass means exit code 0 plus printed markers, and the M01 gate must also be green.

# Findings

The reviewer found no Blocker: both ranges could be paraphrased. Taken together, the Major findings mean the Non-Coder Gate (lines 39, 62) cannot be run by a non-coder as written.

| ID | Sev | Lines | Finding |
|----|-----|-------|---------|
| CO-1 | 🟡 | 74, 11, 23, 29, 33, 37 | The vocabulary is delegated to `GLOSSARY.md` and the ADRs, neither of which is included. Bolded terms are undefined for a reader of this document. |
| CO-2 | 🟡 | 23, 48, 53, 130, 516, 524, 607 | Canonical Source Identity: components, precedence, normalization, and how a DOI containing `/` becomes `<canonical-source-id>.md` are all undefined. Two implementers would produce identities that do not match. |
| CO-3 | 🟡 | 11, 35, 40, 46, 52, 127, 694, 853 | Provenance Manifest has no schema (per source or per chunk? URLs, sha256, licence, channel?). Redaction "from manifests" implies config values inside. The M10 test checks only that the file exists. |
| CO-4 | 🟡 | 11, 30, 50, 52, 601, 615-632 | Staged Artifact Lease: line 11 says the lease verifies, extracts and commits; line 50 places it in M08 only; M08 returns only metadata, with no lease object; line 52 says M08 releases after M10 commits, but M10 does not depend on M08. Who holds the lease is unclear. |
| CO-5 | 🟡 | 11, 25-29, 49, 66, 95-96, 560-613 | Extended Source Endpoint: portal kinds, adapter names, `source_name` vs `adapter_name`, the config and mirrors file formats, and who chooses the adapter for a target are all undefined. The only hint at the intended targets is the "shadow-library" line in Out of Scope. |
| CO-6 | 🟡 | 49, 281, 602, 747 | No typed interface location for the dynamically loaded M07, and no explanation of how strict typing accepts an importlib-loaded object. M11's health-check use is not stated to be dynamic. |
| CO-7 | 🟡 | 695 vs 701-702 | M10's declared dependencies contradict its contract (it uses M06 and M08 types). |
| CO-8 | 🟡 | 281, 227 | "YY >= XX" includes the module itself, so with absolute imports every multi-file module fails. "Non-public internal submodule" is undefined. |
| CO-9 | 🟡 | 281, 308, 326 | `STATIC_IMPORT_FORBIDDEN` has no rule. The M01 test demands "the exact expected rule_id" without naming it. |
| CO-10 | 🟡 | every test line | "Exit code 0" is invisible to a non-coder (it differs in cmd, PowerShell and bash), and there is none on double-click. |
| CO-11 | 🟡 | 15, 62, 93-94, 131-197, 818-819 | Tests need uv on PATH and a terminal at the repo root. The creator of the config files is unstated. The launchers come only in M12. With no per-module `pyproject.toml`, the source of the `rag-forge-*` commands is unexplained. |
| CO-12 | 🟡 | 61, 15, 46, 431, 597, 819 | "100% offline" is contradicted by the model weights, the browser binaries and the launcher downloads. An operator cannot tell a defect from missing one-time setup. |
| CO-13 | 🟡 | 326, 465, 556, 597, 742, 780, 819 | No explicit PASS marker for M01, M04 (JSON reading), M06 (`--exclude-index 2` vs `excluded_canonical_ids`, unclear whether counting starts at 0 or 1, fixture budget not given), M07 (four proofs without markers, warning text not given), M10 (no expected hit), M11 (unknown progress format, no expected result), M12 (what should appear on screen). |
| CO-14 | 🟡 | 16, 20, 34, 35, 37, 40 | Stories with no acceptance coverage: 2 (wizard), 6 (CLI review), 20 (resume), 21 (upload use), 23 (client registration snippet), 26 (manifest redaction). |
| CO-15 | 🟡 | 752, 767, 20, 48 | `inspect`, `doctor` and `init` are undescribed. How a CLI operator edits the plan after `paused_for_review` is undefined. |
| CO-16 | 🟡 | 33, 59, 640-690 | No off-topic verdict; the use of `topic_keywords` and the text-density threshold are undefined. A "truncated corrupt PDF" still starts with `%PDF`, yet it is expected to give `REJECTED_CORRUPT_MAGIC`. |
| CO-17 | 🟡 | 19, 48, 516, 556, 769-772 | It is not said whether the Depth Profile budget counts planned, downloaded or committed sources, or whether rejected and unchecked sources are replaced. |
| CO-18 | 🟡 | 22, 24, 48, 491, 516, 543-544 | No ranking formula and no LLM score field. The role of `provider_priority_rank` (in ranking, or which provider's metadata wins in dedup) is undefined. |
| CO-19 | 🟡 | 39, 46, 135, 341 | Dual Logging: it is ambiguous whether agent logs are written by coding agents or by the running app (the `module_agent` stream). Contents are undefined. |
| CO-20 | 🟡 | 25, 49, 66 | The scope of "zero hardcoded domain names anywhere in code" conflicts with M05's 13 provider API base URLs. It is not enforced. |
| CO-21 | 🟡 | 52, 694, 742 | An atomic commit across SQLite plus file renames is asserted without a mechanism. "Append-atomic" is undefined. |
| CO-22 | 🟡 | 22, 94, 383, 469 | "Web General" is undefined. Credentials needed by CORE, Reddit and Unpaywall are missing. The contents of `secrets.env` are undefined. |
| CO-23 | 🟡 | 15, 818-819 | `run.sh` cannot be double-clicked in macOS Finder by default and needs execute permission. |
| CO-24 | 🟡 | 29, 49, 358-362, 587, 597, 784 | Handoff: challenge detection, wait time, CLI notification and Full-Auto blocking behaviour are all undefined. |
| CO-25..37 | 🟢 | various | "ready-for-agent" undefined; "implementation out of scope" needs "for this phase"; RAG not expanded; no links for Antigravity or the upload targets; "pinned" vs a version range and no `.python-version`; inconsistent command names and offline flags; `violations: 0` vs a tuple; "active folder" undefined and no log file name; no expected candidate count or similarity criterion; non-ASCII prompt may be garbled in a Windows console; `resolvers/` breaks the `mNN_` pattern; no taxonomy or language fields and no source for `preferred_languages`; missing chunk and weight defaults and no location for "pack metadata"; platform binaries in `.runtime/` when the folder is copied across operating systems; "startup" is ambiguous. |
