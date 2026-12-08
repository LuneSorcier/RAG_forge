# Goldfish Review Report (egm-resolve)

Status: resolved. Two items are escalated to the owner, and re-audit residuals are listed at the end.

- **Target:** `.scratch/rag-forge/spec.md`, together with the tickets, ADRs, config examples and glossary.
- **Inputs:**
  - `elephant_audit_notes.md` (E-*)
  - `zoom_out_report.md` (ZO-*, IC-*)
  - `comprehension_report.md` (CO-*)
  - `critic_report.md` (DC-*, ST-*, SY-*)
  - `intermediate_zoom_out_report.md` (A*, B*, N1)
  - `implementation_readiness_report.md` (IR-*, CD-*, SY2-*)
- **Traceability:** the ID-by-ID matrix is in `consolidated_review_report.md`.

Category meanings:

| Category | Meaning |
|---|---|
| PROPOSE FIX | The finding is valid. The fix was applied to the spec, tickets, ADRs, config or glossary. |
| CONTEST | The reviewer's proposed fix would make the design worse against the owner's goals. Reasons are given. |
| ESCALATE | Only the owner can decide. |
| DECLINE | The finding is valid, but the change is not worth its cost in v1. Reasons are given. |

## PROPOSE FIX (applied)

| Group | Findings | Where applied |
|---|---|---|
| Hidden coupling: undeclared dependencies, transitive library stacks, importlib seam, dependency rule that contradicts itself | E-01..E-05, E-07, ZO-B2, ZO-B3, ZO-M1, ZO-M2, IC-1, IC-2, CO-6..CO-9, DC-B3, DC-M2, DC-M14, A1 (diagnosis), IR-5, IR-15, IR-18, CD-12, CD-13, SY2-2, SY2-4, SY2-40 | Cross-Module Rules 1-5; Names; per-module `pyproject.toml`; light `contracts` and `api` submodules; M15 owns the types M16 and M17 see; ADR-0005; M15 no longer depends on M12 (ticket 19) |
| Oversized modules | E-06, E-12..E-14, ZO-M12, DC-M9, IC-17, IC-18, A7 (two LLM paths, unnamed libraries, in-process timeout) | 18 modules: LLM separate from embeddings; harvest core plus 3 provider modules; orchestrator separate from CLI; launchers in M01. One OpenAI-compatible adapter. Library table. Killable child process in M13 |
| Shared mutable state and multiple writers | E-16..E-20, ZO-M7, ZO-M15, IC-6, IC-11 (first half), IC-15, IC-19, CO-3, CO-4, CO-17, CO-21, DC-M1, DC-M3, DC-M16, A4, IR-2, IR-16, IR-17, CD-1, CD-2, CD-11, SY2-7 | Rule 7; the one-writer table; `NO_SHARED_MUTABLE_STATE` with an exact allow-list and an M01 exemption; frozen dataclasses for runtime objects; `for_job()`; M12 returns links only, so M11 is the only `.staging/` writer |
| Comment ban and readability gate | E-21..E-24, ZO-M9..ZO-M11, IC-9, IC-10, DC-M5, DC-M6, A6, CD-3..CD-5, CD-8, CD-28, CD-32, IR-28, IR-29 | Deliverable 2A and 2C: every comment token in every file type; readability limits; formatter check; mypy only; named per-file ignores; `py.typed`; `LOCK_DRIFT`; explicit `description=` on routes and tools |
| Dual Logging | E-25, E-26, ZO-M8, IC-7, CO-19, DC-M4, SY-M10, A5, SY2-23 | Rule 9 (both layers, paths, headings, tree hash); `AGENT_LOG_CURRENT`; judge check J2; M18 logs only to file |
| Non-coder acceptance | E-27..E-29, ZO-B1, ZO-B4, ZO-M18, IC-3, IC-4, IC-8, CO-10, CO-11, CO-13, CO-14, CO-23, DC-B4, DC-M10, DC-M21, DC-M22, SY-B1, SY-M3, ST-M3, A3, IR-1, IR-6, IR-10, IR-27, IR-34, IR-35, SY2-6, SY2-10..SY2-24 | Rule 10: an external judge, golden SHA-256 values, J1-J3, a shared model cache, logs copied back; numbered plain-language checks in every module; the M15 demo kit; manual checks; `run.bat verify all` |
| Launchers and portability | IR-9, IR-25, IR-26, CD-6, CD-7, CD-9, CD-10, CD-33, SY2-1, SY2-46, SY2-48 | Rule 11; `launch` dispatch in M01; uv env vars; `PYTHONUTF8`; `.gitattributes`; tree hash with LF normalisation; `run.command`; `platform.txt` with the absolute path; M18 client config bypasses the launcher |
| Missing interface facts | CO-1, CO-2, CO-15, CO-16, CO-18, CO-20, CO-22, CO-24..CO-37, IR-3, IR-4, IR-7, IR-8, IR-11..IR-14, IR-19..IR-24, IR-30..IR-33, IR-36, CD-14, CD-15, CD-18..CD-27, CD-29..CD-31, CD-34, SY2-5, SY2-8, SY2-9, SY2-25..SY2-39, SY2-41..SY2-45, SY2-47, SY2-49..SY2-51 | Shared Definitions (vocabulary, slug, identity, outcome mapping, manifest, front matter, tree hash, secret patterns, notation); Settings table; every module's entry functions, rules and errors; M14 schema and RRF; M13 verdict order and formats; the M04 registration call; M06 HTTP client and ranks; M15 events, statuses and conversions; M17 routes and token; `runtime_config.example.yaml` rewritten; `secrets.example.env` added |
| Security risks | E-31, E-32, E-34, DC-M15, DC-M18, DC-M20, IR-22 | SSRF block through `DestinationPolicy`; size caps; fencing of harvested text; `untrusted_content` flag; Host check and per-launch token; allow-listed manifest; `clean-copy` copies only tracked files |
| Claims the mechanisms don't support | SY-B2, SY-M1..SY-M7, SY-M11, SY-M14, CO-12, ST-M4, A8 | Calibrated feature spec: first run online and every later run offline; `clean-copy`; no "atomic" or "never" claims; status line |
| Document structure | DC-B1, DC-B2, ST-B1, ST-B2, ST-M1..ST-M4, ST-N1..ST-N6, SY-N1..SY-N13, B12, N1 | Alternatives Considered and Risks tables (R-01..R-19); Proposed Architecture; module template |
| ADRs and glossary | CD-16, CD-17, CD-34 (glossary), E-35 | ADR-0005 added; ADR-0001, 0002, 0003 and 0004 amended; Create/Modify/Keep marks in the tree; glossary: Depth Profile, Reserve Source, Topic Check, Deferred Handoff |
| Smaller fixes adopted from Stage 8 | B7, B8, B10, A7 (topic check), B4 (minimal M12 shape) | Default journal instead of WAL; `filelock` instead of PID files; no structlog or pydantic-ai; topic check moved to M15 with embeddings; M12 returns link and headers, never waits in Full-Auto |

## CONTEST

| Finding | Reviewer proposal | Why the plan keeps its design |
|---|---|---|
| A1, B2 | One shared, data-only contracts module imported by every pipeline module | It would make one module that every other module depends on. A field change there re-verifies all 18 modules, which is the cascade the owner asked to prevent. The real defects A1 found (undeclared dependencies, transitive library stacks, importlib) are fixed directly: declared imports, light `contracts` submodules that cannot import heavy libraries, and consumer-owned types at the volatile seams. |
| B1 | One root project instead of a uv workspace with a `pyproject.toml` per module | A single dependency list edited by every agent is a shared mutable file across module folders. Per-module files give each module ownership of its declarations, and root constraints keep versions aligned. |
| B3 (central overrides part) | `[[tool.mypy.overrides]]` in the root file instead of per-module `typings/` | Same reason: per-module stubs keep each change inside the owning folder. The rest of B3 (mypy only) was adopted. |
| B5, and A1's "keep 13 modules" | No further splits | The owner's checklist asks for splits that prevent cascading errors. Each kept split separates a different reason to change: a remote LLM against local models, three provider APIs that change independently, a CLI against a Web UI over one orchestrator, launchers against a web server. |
| B11 (cancel token) | Drop cancellation; killing the process is enough | Killing the process also kills the Web UI. The Cancel button needs a per-job token. |

## ESCALATE (owner decision required)

| Risk | Question | Effect until decided |
|---|---|---|
| R-10 (E-33, ZO-M6, ZO-M14, DC-M13, SY-M8, SY-M9, A2, B4) | Should Extended Source Endpoints exist in v1, and only for portals the operator is licensed to use? The shipped `selectors.yaml` and the glossary's "open-mirror content" fit shadow-library mirrors, which conflicts with Out of Scope (no paywall circumvention). | Tickets 12 and 19 are `needs-info`. v1 is complete without them, because M15 injects `NoExtendedAccess`. |
| R-11 (ZO-M13 part, CO-22 part, IR-36) | Which search backend should Web General use (for example a self-hosted SearXNG URL), with which keys? Or drop it? | M09 builds only the "skipped as not configured" path for Web General. |

## DECLINE

| Finding | Why not in v1 |
|---|---|
| A7 / Stage 8 owner decision 3 (cut the provider set) | The owner asked for 13 Primary Open Sources. The provider split keeps each module small, and every provider without credentials is skipped. |
| A4 (delete the raw file right after extraction) | Holding the lease until commit or rejection is equally simple and keeps "one source in flight" as a single invariant. A crash costs a re-download either way. |
| B6, IC-11 (second half): overlapped downloads | Adds concurrency for seconds per source. |
| B9 (drop the golden hash) | It costs one line per ticket and stops an agent from editing its own pass criteria. |
| B11 (line-based comment checks; drop Ruff `S`) | The real parsers are already dependencies and do not misread `#` inside quotes. `S` stays, with named per-file ignores. |
| DC-M19 (several export profiles) | Out of scope for v1 (merged export bundles). |

## Re-audit residuals

The single permitted re-audit (implementation readiness and codebase details) was launched on the final `spec.md`. The independent synthesizer pass was launched at the same time. All three stopped at the account's 5-hour usage limit before reporting.

- **Convergence not proven.** The review loop's rule of two consecutive clean rounds is not met.
- **Statuses are self-assessed.** The statuses in `consolidated_review_report.md` were compiled by the Elephant.
- **One residual found and fixed by the Elephant:** M13's acceptance command now says to run `run.bat m13 fetch-ocr-models` once first.
- **Next step.** Re-run the two re-audit reviewers after the limit resets, then apply any 🔴 they report.

## Second revision (2026-12-08): owner decisions and re-audit

**Owner decisions applied:** search in 33 languages; R-10 decided (M12 kept, optional, pattern-agnostic, inactive until a `base_url` is filled in); R-11 decided (free web-search services only, plus web-page extraction). Tickets 12 and 19 are now ready-for-agent.

**Re-audit run:** egm-implementation-readiness (IR2-1..25, verdict NOT READY: 3 🔴) and egm-codebase-details (CD2-1..24, 1 🔴). This was the one permitted re-audit for this stage, scoped to the revised parts.

| Category | Findings |
|---|---|
| PROPOSE FIX (applied) | IR2-1 (public `BriefDraft`, `QueryRepair`, `ScoreBatch`; fixed call order), IR2-2 (`ProviderHttpError`), IR2-3 (settings models exported; `BuildDefaultsCommand`), IR2-4 (round-robin cap; document query first), IR2-5 (provider-language table), IR2-6 (URL-only fingerprint; Wikipedia `landing_url`), IR2-7 (`char_script` with a fixed range table), IR2-8 (exactly 3 queries; override order; no English fallback for non-English prompts), IR2-9 (keys only in headers; fixture key format), IR2-10 (handoff results; headless or headed), IR2-11 (health reports passed to the adapter; probe and failure defined per URL), IR2-12 (identifier order), IR2-13 and CD2-1 (`href`, else `src`, resolved), IR2-14 (`read_config_mapping`, `read_config_text`, deep merge, mirrors path), IR2-15 (full config key lists and types), IR2-16 (`WarningRaised` event), IR2-17 (`source_url`, link resolution), IR2-18 (`ocr_model_status`; CLI default), IR2-19 (`source_markdown` table), IR2-20 (separate test pack), IR2-21 with CD2-3 and CD2-4 (calibrated `relevance` scale; thresholds calibrated by tickets 04 and 15), IR2-22 (merge rule for `source_kind`, `language`), IR2-23 (ticket 19 precondition and literal), IR2-24 (placeholders count as empty; `schema_version`), IR2-25 (heading search form; snippets from text; typed payload), CD2-2 (FTS5 categories include Mn, Mc), CD2-5 (PubMed names with English queries), CD2-6 (Internet Archive code or name), CD2-7 (OpenAlex codes recorded), CD2-8 (`rapidocr` 3.x plus `onnxruntime`), CD2-9 (OCR model choice by hint source; dictionary coverage check), CD2-10 (scoped cookies in an `httpx.Cookies` jar; User-Agent and Referer), CD2-11 (one user agent for harvest and download), CD2-13 (Exa credit wording), CD2-14 (Stack Exchange key, backoff, quota), CD2-15 (402, 432, 433; 401 and 403 as key rejected; Bearer), CD2-16 (ddgs exception and field mapping), CD2-17 (MARC bibliographic codes), CD2-18 (Korean rationale), CD2-19 (letters are category L*), CD2-20 (model lineage wording), CD2-21 (quote doubling, empty words, snippets, ICU wording), CD2-22 (more sentence ends), CD2-23 (title encoding), CD2-24 (redundant NFKD step removed) |
| ESCALATE, then decided | CD2-12 (owner decision 2026-12-08: keep `ddgs`, on by default, as a named exception): `ddgs` depends on `primp`, a browser-fingerprint impersonation client, which conflicts with the owner's Out of Scope ban on fingerprint-evasion libraries. Recorded as risk R-23; `ddgs` is built and tested but left out of the default backend order until the owner decides. |
| CONTEST / DECLINE | none |

**Convergence:** not reached. Every 🔴 finding has a fix, but the stage's re-audit budget is used up, so no second clean round has confirmed them.
