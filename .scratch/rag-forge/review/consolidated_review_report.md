# Consolidated Review Report (EGM uninterrupted mode)

- **Target:** `.scratch/rag-forge/spec.md`, the 13-module plan received on 2026-12-08, together with its tickets, ADRs, config and glossary.
- **Stages run:**
  - 5 (zoom-out and inventive catalyst)
  - 6 (comprehension)
  - 7 (design, structural and style critics)
  - 8 (intermediate zoom-out)
  - 9 (implementation readiness, codebase details and style). Stage 9 ran on the 18-module rewrite.
- **Re-audit:** the single permitted re-audit of the final spec, and the independent synthesizer pass, were both stopped by the account's 5-hour usage limit before they reported. This report was compiled by the Elephant instead, so its statuses are self-assessed.

## Finding counts

| Source | 🔴 | 🟡 | 🟢 |
|---|---|---|---|
| Elephant notes (E-01..E-36) | 9 | 21 | 6 |
| Stage 5 (ZO-B1..B4, ZO-M1..M19, ZO-N1..N9, IC-1..IC-21) | 4 | 19 + 21 IC | 9 |
| Stage 6 (CO-1..CO-37) | n/a (comprehension gaps) | n/a | n/a |
| Stage 7 (DC, ST, SY) | 8 | 40 | 32 |
| Stage 8 (A1-A8, B1-B12, N1) | 3 | 11 | 7 |
| Stage 9 (IR, CD, SY2) | 21 | 82 | 18 |

## Prioritized Tasks

| ID | Sev | Problem | Fix | Status |
|---|---|---|---|---|
| T-01 | 🔴 | Modules import types from undeclared modules; transitive stacks; importlib seam | Declared imports per module; light `contracts` and `api` submodules; no dynamic imports | applied (Cross-Module Rules 1-5, Names) |
| T-02 | 🔴 | Extended access adds a second `.staging/` writer and has an unclear legal scope | M12 returns a link only; port owned by M11; injected by M15; scope escalated | applied, plus escalated (R-10) |
| T-03 | 🔴 | No shared verification path; modules grade themselves; launchers arrive late | Launchers in M01; one `verify` command; external judge with golden hashes and J1-J3 | applied (Rule 10, Rule 11) |
| T-04 | 🔴 | Gate rejects code the plan itself requires (ConfigDict, TypeVar, aliases, M01's folder literals) | Exact allow-list; PEP 695; class-keyword config; M01 exemption | applied (Deliverable 2C) |
| T-05 | 🔴 | Lint rules with no inline escape block required code | Named per-file ignores fixed by the plan; extended test ignores; `py.typed` | applied (Deliverable 2A) |
| T-06 | 🔴 | Hashes differ between operating systems (CRLF); launcher line-ending and executable-bit faults | `.gitattributes`, LF-normalised hashing, `run.command` with `cd` | applied (Shared Definitions, Rule 11, tree) |
| T-07 | 🔴 | M16 and M17 depend on types they don't declare; M15 depends on the `needs-info` M12 | M15 owns the views, prompt and setup command; ticket 19 adds M12 later | applied (M15, ticket 19) |
| T-08 | 🔴 | Demo mode undefined; reserve can never be exercised | M15 demo kit: 5+1 budget, login page, loopback server | applied (M15 Rules) |
| T-09 | 🔴 | M06, M15 and M02 contracts are empty or missing entry points | Entry functions, events, results, HTTP client, ranks, `open_runtime`, `secret()` | applied (M02, M06, M15) |
| T-10 | 🔴 | M18 has no serve command, and a launcher-based snippet corrupts stdout | `rag-forge-mcp serve`; the snippet calls the venv executable | applied (M18) |
| T-11 | 🔴 | Self-tests on a temporary copy re-download models and lose logs | `--cache-root`; the judge copies logs back | applied (Rule 10) |
| T-12 | 🟡 | Multiple writers per path; atomic-commit claim | One-writer table; SQLite truth plus regenerated exports | applied (Rule 8, M14) |
| T-13 | 🟡 | Logging layers undefined | Rule 9 paths, fields, headings, tree hash; J2 check | applied |
| T-14 | 🟡 | Readability not enforced after the comment ban | Complexity, argument, line and name limits; formatter; `description=` | applied |
| T-15 | 🟡 | Two type checkers deadlock | mypy only | applied |
| T-16 | 🟡 | Oversized modules | 18 modules; one LLM adapter; named libraries | applied |
| T-17 | 🟡 | Vocabulary, slug, identity and outcome words undefined or inconsistent | Shared Definitions | applied |
| T-18 | 🟡 | Settings don't match the example config; no defaults | Settings table; `runtime_config.example.yaml` rewritten; `secrets.example.env` | applied |
| T-19 | 🟡 | M14 schema, tokenizer, query escaping and RRF missing | M14 Rules | applied |
| T-20 | 🟡 | M13 child process, verdict order, EPUB, OCR model, truncated PDFs | M13 Rules | applied (OCR model URLs are recorded by ticket 13's first task) |
| T-21 | 🟡 | M04 model registration, size, prefixes, tokenizer, fake engine | M04 Rules | applied (ONNX SHA-256 recorded by ticket 04's first task) |
| T-22 | 🟡 | Security risks: SSRF, CSRF, prompt injection, manifest leaks, secrets in copies | DestinationPolicy; token and Host check; fencing; allow-listed manifest; `clean-copy` of tracked files | applied |
| T-23 | 🟡 | Uncalibrated claims (offline, zero setup, never leaks, atomic) | Feature spec rewritten | applied |
| T-24 | 🟡 | No Alternatives or Risks sections | Tables with 16 decisions and R-01..R-19 | applied |
| T-25 | 🟡 | Acceptance sentences use jargon; counts don't add up | Numbered plain-language checks; the generator asserts every count | applied (counts verified by script) |
| T-26 | 🟡 | ADRs contradict the plan | ADR-0005 added; ADR-0001 to 0004 amended | applied |
| T-27 | 🟡 | Web General has no backend | Skipped path only, until the owner decides | escalated (R-11) |
| T-28 | 🟡 | Shared contracts hub, one root project, central mypy overrides, fewer modules (Stage 8) | Kept the per-module design | declined (contested; see goldfish report) |
| T-29 | 🟢 | Overlapped downloads, export profiles, removing Ruff `S`, line-based comment checks | Not adopted | declined |
| T-30 | 🟢 | WAL plus seal; PID lock recovery; deferred unlink | Default journal; filelock; failed delete stops the build | applied |

## Traceability Matrix (by finding group)

The ID-by-ID grouping is in the PROPOSE FIX, CONTEST, ESCALATE and DECLINE tables of `goldfish_review_report.md`. Each group maps to tasks here:

| Goldfish group | Tasks |
|---|---|
| Hidden coupling | T-01, T-07, T-09 |
| Oversized modules | T-16 |
| Shared mutable state and multiple writers | T-04, T-12 |
| Comment ban and readability gate | T-05, T-14, T-15 |
| Dual Logging | T-13 |
| Non-coder acceptance | T-03, T-08, T-11, T-25 |
| Launchers and portability | T-06, T-10 |
| Missing interface facts | T-09, T-17, T-18, T-19, T-20, T-21 |
| Security risks | T-22 |
| Claims the mechanisms don't support | T-23 |
| Document structure | T-24 |
| ADRs and glossary | T-26 |
| Smaller fixes adopted from Stage 8 | T-02, T-30 |
| CONTEST rows | T-28 |
| ESCALATE rows | T-02, T-27 |
| DECLINE rows | T-29 |

## Open Items

- **R-23 decided (2026-12-08):** `ddgs` stays, on by default, as a named exception to the fingerprint-evasion ban limited to M09. No owner question is open.
- **Convergence not reached.** The one permitted re-audit after the second revision found 4 🔴 items (IR2-1..3, CD2-1) and about 45 smaller ones; all have fixes in `spec.md`, but no further clean round has confirmed them.
- **Toolchain claims not yet re-checked** (the earlier re-audit was cut off, and this one was scoped to the revised parts): PEP 695 generics with Pydantic 2 and the mypy plugin; `[tool.uv] constraint-dependencies` in a virtual workspace; sqlite-vec `vec0 ... distance_metric=cosine`; fastembed `add_custom_model` arguments; `UV_UNMANAGED_INSTALL`.
- **Facts recorded at ticket start:** the ONNX file SHA-256 and `cosine_floor` calibration (ticket 04); OpenAlex language codes and the PubMed name table (ticket 07); Open Library's language parameter (ticket 08); the free tiers, the `ddgs` licence and its `primp` dependency (ticket 09); the per-script OCR models, URLs, SHA-256 values and Latin dictionary coverage (ticket 13); the `min_topic_similarity` calibration (ticket 15); the uv installer version and the exact tool pins (ticket 01).
