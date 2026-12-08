# Stage 7: Critic Review (FeatureRange)

**Target:** `.scratch/rag-forge/spec.md`, FeatureRange lines 1-76
**GoldfishContext:** GLOSSARY.md, ADRs 0001-0004, config files, `.gitignore`, issues 01-13
**Reviewers:**
- `egm-design` (standard `feature-spec-standard`): completed. 4 Blockers, 22 Majors, 13 Nits.
- `egm-structural` (standard `feature-spec-standard`): completed. 2 Blockers, 4 Majors, 6 Nits.
- `egm-style` (no standard): completed. 2 Blockers, 14 Majors, 13 Nits.

**Failed Reviewers:** none
**Mode:** uninterrupted single pass (no in-stage loop). Resolution happens after Stage 9 in `goldfish_review_report.md`.

## Design (egm-design): verdict FAIL against the Feature Specification Standard

| ID | Sev | Lines | Finding (condensed) |
|----|-----|-------|---------------------|
| DC-B1 | 🔴 | 42-53, 74 | Alternatives Rule unmet. Undefended decisions: 13 modules vs core+plugins; serial streaming vs pipelining under a byte budget; importlib vs constructor injection; per-candidate LLM scoring vs embedding-only or a cross-encoder; uv bootstrap vs a frozen bundle; Pyright+Mypy vs one; per-source Markdown vs merged bundles; Ollama default vs cloud. ADR-0001 rejects multi-file partial writes, yet the pack is multi-file. |
| DC-B2 | 🔴 | 11, 25-29, 40, 49-53, 66-67 | No Risks & Limits section: browser automation against third-party portals, untrusted document parsing, an unauthenticated loopback server that writes secrets, third-party text sent to LLMs and to MCP clients, multi-day worst-case runs. |
| DC-B3 | 🔴 | 27, 44-53, 75 | The extended-access seam has no contract owner and cannot be built under the spec's own rules. The startup health-check owner is unnamed. Install and import-failure behaviour when disabled is undefined. Fix: M08-owned Protocol, null resolver injected by M11, optional `extended` dependency group. |
| DC-B4 | 🔴 | 39, 44, 57, 60, 62, 75 | Acceptance tests grade themselves: the same agent writes the module and its PASS printer. The peak staging count is self-reported. M01 never checks that tests exist or fail on a broken module. Fix: tests frozen with a checksum M01 verifies, a planted-defect check, invariants measured externally. |
| DC-M1 | 🟡 | 34, 36, 52, 53 | Cross-store atomic commit is impossible; JSONL appends can tear; per-source manifest rewrite is O(n); the authoritative store for resume is unnamed. SQLite as the truth, pending-marker ordering, reconcile at startup, kill-between-steps test. |
| DC-M2 | 🟡 | 44-53 | No checkable public-interface marker; declared-vs-actual dependencies unchecked; no home for shared types; M05 transitively pulls fastembed through M04; M13 drags in the OCR, PDF and downloader stacks through M10; retry logic has no owner. |
| DC-M3 | 🟡 | 44-53 | Zero shared mutable state is neither stated nor enforced (global logging config, model singleton, rate limiter). Multi-writer files: plan, logs, pack. Journal-mode dilemma (WAL side files vs SQLITE_BUSY). No cross-process staging lock; a second process's sweep can delete another's in-flight file. |
| DC-M4 | 🟡 | 39, 46, 53, 62 | Per-module log layer undefined (dev journal vs runtime stream); runtime writes would mutate the source tree. Root layer: logger injection, correlation, multi-process appends, retention, M13 stdout ban all unspecified. Each module should print `ROOT_LOG_EVENTS=n`. |
| DC-M5 | 🟡 | 45 | Pragma ban plus two strict checkers plus poorly typed libraries leaves no approved escape hatch; `.pyi` scanning unstated. |
| DC-M6 | 🟡 | 25, 28, 39, 45, 53 | No readability replacement for comments (naming, size, complexity limits, a findable "why"). YAML loses operator guidance. MCP and FastAPI descriptions come from docstrings, so explicit `description=` must be mandatory. Per-module README and config JSON Schema suggested. |
| DC-M7 | 🟡 | 11, 30, 34, 50, 60 | Single-file rule breakable: `finally` doesn't run on kill; Windows open-handle and antivirus locks block the delete; Playwright temp-folder copy; OCR, EPUB and repair temp files; sweep race; no free-space check. Fixed slot file, stop on failed delete, Playwright `downloads_path` in staging. |
| DC-M8 | 🟡 | 31-32, 51 | Hard timeout needs a killable subprocess with memory caps. CPU OCR of large scanned books will time out; prefer provider text layers, page-capped partial verdict, stated throughput. |
| DC-M9 | 🟡 | 44-53, 75 | Oversized: M05 (13 providers), M11 (orchestrator+CLI+10 dependencies), M12 (server+UI+bootstrappers), M09 (5 formats+OCR+chunking), M02 (grab-bag). "Fits one context" unbacked. |
| DC-M10 | 🟡 | 15, 17, 46, 53, 62 | Bootstrap arrives in M12; double-clicking `.sh` opens an editor; the exec bit is lost; uv Python, cache and `.venv` default to the user profile; first run needs network; repo-root discovery for MCP launched from another working directory; Ollama is an OS install. |
| DC-M11 | 🟡 | 15-53 | Undecided dependencies: PDF parser and rasterizer, EPUB, HTML boilerplate, HTTP client, file lock, MCP SDK, comment-aware YAML/TOML scanners, licence review (AGPL). Unverified: e5-small in fastembed; rapidocr pulls non-headless opencv (needs libGL) and may be superseded by the unified `rapidocr` package; Pyright needs Node; sqlite extension loading in uv's Python; Playwright system libraries on Linux. |
| DC-M12 | 🟡 | 22, 48 | Provider access unbacked: CORE key, Unpaywall email, polite-pool mailto, Semantic Scholar throttling, Reddit OAuth and data terms; Web General undefined; Unpaywall is a resolver; no config fields; "prioritized" undefined. |
| DC-M13 | 🟡 | 25, 29, 49, 66 | Extended access purpose ("authorized institutional portals") conflicts with the mirror semantics in the glossary, config and selectors. Paywall circumvention moves from code into config. No licence or attribution carried into the Markdown. Either model institutional access (proxy prefix, SSO) or document the exposure and require operator attestation. |
| DC-M14 | 🟡 | 40, 49, 51, 53, 67 | Attack surface: loopback UI open to CSRF and DNS rebinding; SSRF from untrusted metadata URLs into 127.0.0.1:11434, the UI or the LAN; decompression bombs; indirect prompt injection through LLM ranking and MCP; config-selected importlib target. |
| DC-M15 | 🟡 | 35, 40, 46, 52 | The Provenance Manifest leaks operator data in shared packs (endpoint domains, URL tokens, absolute paths with the username). Use an allowlisted schema, strip query strings, store relative paths, add a manifest redaction check. |
| DC-M16 | 🟡 | 19, 33, 48 | Depth budget not predictable: no reserves or backfill; attempted vs committed is unclear. |
| DC-M17 | 🟡 | 17, 21, 33, 51 | Topic-relevance gate promised but absent. Keyword-based relevance without M03 falsely rejects Portuguese and Spanish sources. Drop it, or specify the method, threshold, code and a multilingual fixture. |
| DC-M18 | 🟡 | 16-19, 24, 29-31, 48 | No cost, time or resource budgets: LLM scoring of 13×50 candidates on CPU qwen2.5:14b; ≈437 h worst case for Mariana Deep; handoff blocks Full-Auto; the default model is too large for the persona's laptop. |
| DC-M19 | 🟡 | 7, 35 | Export platform limits (Custom GPTs ~20 files, NotebookLM free tier ~50 sources; verify) vs up to 250 Markdown files. Add export profiles that merge files. |
| DC-M20 | 🟡 | 21, 34, 48, 52-53 | Resume and re-run undefined: an LLM-derived slug drifts or collides; no retry policy; config and model changes between runs. A run manifest, a deterministic slug, refusal on mismatched models. |
| DC-M21 | 🟡 | 15, 59-62 | Testing omits M12, cross-OS launcher checks, opt-in live smoke tests and a fixture refresh procedure. |
| DC-M22 | 🟡 | 62 | Non-Coder Gate has no uniform output and no per-module wrapper (`rag-forge-verify MXX`), and no record of which modules are done. |
| DC-N1..N13 | 🟢 | various | Lease credited with verification; premature status; two fallback-URL sources; the committed selector manifest conflicts with operator edits (needs a git-ignored override); FTS5 tokenizer (use `unicode61 remove_diacritics 2`); query model must match the pack; two config wizard owners; CLI review needs JSON editing; comment detection needs real tokenizers; "sequential" mixes build order with imports; missing non-goals (incremental refresh, merging, concurrent builds, air-gapped first run, localization); handoff needs a relaunch with saved session; preprint-to-DOI identity not linked. |

## Structural (egm-structural): verdict FAIL

| ID | Sev | Lines | Finding |
|----|-----|-------|---------|
| ST-B1 | 🔴 | 1-76 | No Alternatives Considered section. Several decisions have no alternative anywhere, even in the ADRs. ADR-0002 option 3 and ADR-0003 option 1 only praise the chosen option. |
| ST-B2 | 🔴 | 1-76 | No Risks & Mitigations section: non-atomic commit, multi-day Mariana Deep worst case, no LLM scoring cap, secrets travel with a copied folder, no auth or origin policy on the loopback server, prompt injection from harvested text, handoff session retention, provider terms of service, offline-after-setup constraint. Suggest a Risk / Impact / Mitigation / Owner table. |
| ST-M1 | 🟡 | 9-11, 42-53, 75 | No Proposed Architecture section. No module table (ID, name, responsibility, allowed dependencies, ticket) and no pipeline diagram; the L53 flow omits M03, M07 and plan persistence. |
| ST-M2 | 🟡 | 16, 21, 27, 33, 46, 49, 51, 53, 75 | Spec, stories and tickets disagree on ownership: health checks (M07, M08 or M11); setup wizard (M02 ticket, M11 init, M12); topic-relevance owner; M13's M03 edge; "provider category weights"; Markdown input format. |
| ST-M3 | 🟡 | 58-61 | Testing matrix omits M12; "M09 chunking" mislabels extraction fixtures. |
| ST-M4 | 🟡 | 3, 70 | "ready-for-agent" vs "implementation out of scope in this phase". Inconsistent status line formatting. |
| ST-N1..N6 | 🟢 | various | Goals not set out (US25 is a constraint, not a goal); inconsistent bolding and term drift ("extended access layer", "shadow-library" is a term the glossary says to avoid); references aren't links and use partial ADR names; module labels don't match ticket names; paragraphs too dense (L7, L11, L53); no visible spec/plan boundary. |

## Style (egm-style): verdict "changes required"

| ID | Sev | Lines | Finding |
|----|-----|-------|---------|
| SY-B1 | 🔴 | 62, 75 | The non-coder pass signal is undefined ("clear", "clean", "green"). Exit codes are invisible; pass markers differ per module. Name one literal final line, matched by the exit code. |
| SY-B2 | 🔴 | 40 with 15 | "Sharing the repository never leaks credentials" is false for a copied folder (`secrets.env` travels with it). Calibrate the claim and add a caveat at the copy step. |
| SY-M1 | 🟡 | 7 | One ~95-word sentence; unsourced frequency claims; category error (image-only PDFs download fine, extraction fails). |
| SY-M2 | 🟡 | 11 | The Lease is credited with verifying, extracting and committing (wrong actor); "Extended Source Endpoint plugin" merges two concepts; per-module vs app-level surfaces are conflated; "AI-ready". |
| SY-M3 | 🟡 | 15 | "any machine", "zero manual setup" contradicted by the wizard, API keys and first-run internet. |
| SY-M4 | 🟡 | 17, 61 | Offline claims exceed the evidence; calibrate to "after the first bootstrap fills `.runtime/`". |
| SY-M5 | 🟡 | 11, 17, 35-37 | Unmeasured: "accurately", "costs nothing" (cloud LLM scoring is billed), "clean", "fast", "natively". |
| SY-M6 | 🟡 | 7, 35 | Upload to NotebookLM and others is untested; vendor file-count limits. |
| SY-M7 | 🟡 | 23, 28, 57 | "never" claims exceed the mechanism (preprint vs DOI; selector-only changes; behaviour-preserving refactors). |
| SY-M8 | 🟡 | 26 | "skip silently" contradicts output-based verification; log `skipped_unconfigured`. |
| SY-M9 | 🟡 | 25, 49 | "zero hardcoded domains anywhere" conflicts with M05 provider hosts; no gate rule checks it. |
| SY-M10 | 🟡 | 46 | Dual Logging writer unnamed; term drift across the four names. |
| SY-M11 | 🟡 | 50, 30, 60 | `finally` credited for kill and power-loss cases that only the startup sweep covers. |
| SY-M12 | 🟡 | 52, 11 | "Atomic Dual-Format" is not atomic across formats; "append-atomic" is coined. |
| SY-M13 | 🟡 | 33, 51 | Integrity Verdict scope mismatch (density, topic); "relevance" vs "alignment". |
| SY-M14 | 🟡 | 70 vs 3, 75 | Project-phase statement inside Out of Scope. |
| SY-N1..N13 | 🟢 | various | "strict" as filler; vague adverbs (cleanly, gracefully, polite, cohesive); redundant pairs; unglossed jargon (Deep-Module, Poka-Yoke, seam, zero-build, append-atomic, disk hygiene); single-click vs double-click; inconsistent glossary marking; "Web General"; RRF fuses ranks, not scores; "exact page" for formats without pages; incomplete stand-in list; line 45 hard to parse; "domain" used for both a Python module and a web host; small wording fixes. |

## Stage 7 summary

All three critics fail the FeatureRange on the same two structural gaps: no Alternatives Considered and no Risks & Mitigations. The design critic adds two architectural blockers: the extended-access seam has no owner, and acceptance tests grade themselves. Everything else repeats Stage 5 and Stage 6 findings with more evidence: non-atomic commit, shared mutable state, unwired agent logs, offline overclaims, provider credentials, extended-access compliance, oversized modules, and the M11/M12 ports.
