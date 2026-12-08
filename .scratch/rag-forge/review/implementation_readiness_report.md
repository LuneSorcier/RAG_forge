# EGM Stage 9: Implementation Readiness Report

- **Target:** `review/revised-detailed-plan.draft.md`. This is the 18-module rewrite produced after Stages 5-7. Stage 9 ran on it rather than on the original, so it also serves as the loop's second-round audit.
- **Reviewers:**
  - `egm:egm-implementation-readiness`: IR-1 to IR-36
  - `egm:egm-codebase-details`: CD-1 to CD-34
  - `egm:egm-style`: SY2-1 to SY2-51
- **Totals:** 21 🔴, 82 🟡, 18 🟢.

Dispositions are recorded in `goldfish_review_report.md`. Each finding below is reduced to one line; the reviewers' full text is in the session transcript.

## Implementation Readiness (IR)

| ID | Sev | Finding | Fix proposed |
|----|-----|---------|-------------|
| IR-1 | 🔴 | The judge protocol is undefined: self-test command, result exchange, temporary layout, fixtures, and where the golden hash lives | `rag-forge-mNN self-test --root --report`, a JSON report, a judge-made temporary root, and a `Golden SHA-256:` line in the ticket |
| IR-2 | 🔴 | The shared-state rule rejects defs, TypeVar, NewType, aliases, `model_config` and `Field`, plus M01's own folder literals | An exemption list, PEP 695 syntax, and an M01 exemption |
| IR-3 | 🔴 | No values for `SourceKind`, `ExecutionMode` or `DepthProfileName` | List the literals |
| IR-4 | 🔴 | M02 has no secret read, no open function, no storage rules, and no path to M12's files | `open_runtime`, `secret()`, section storage rules, `read_config_file` |
| IR-5 | 🔴 | M16 and M17 use types from M10, M12, M14 and M03 that they don't declare | M15 contracts: ReviewPlanView, QueryResult, a handoff Protocol, a setup command |
| IR-6 | 🔴 | Demo mode is undefined, and with Quick's budget a reserve can never be used | A demo kit owned by M15, with budget 5+1 and a loopback server |
| IR-7 | 🔴 | M06 has no HTTP client API, runner, exceptions, settings, fixture format or priority ranks | Specify all of them |
| IR-8 | 🔴 | M15 events and result types have no fields; doctor and provisioning are undefined | Define each event with a `kind`, plus DoctorReport and the provisioning steps |
| IR-9 | 🔴 | M18 has no serve command, and a launcher-based snippet would corrupt stdout | `rag-forge-mcp serve`; the snippet calls the venv executable directly |
| IR-10 | 🔴 | A temporary copy re-downloads models every run, and the printed log path points into a deleted folder | `--cache-root` points at the real `.runtime`; the judge copies logs back |
| IR-11 | 🟡 | The M14 reader can't take an injected embedder; the keyword-only trigger is undefined; M18 has no sample pack | `engine_factory`, `write_sample_pack` |
| IR-12 | 🟡 | Manifest fields don't fit outcome records; return models are missing | Optional fields, return models, `recorded_outcomes()` |
| IR-13 | 🟡 | Retrieval algorithm and schema are missing | Tokenizer, query escaping, RRF k=60, vec0 table, schema |
| IR-14 | 🟡 | Handoff wiring is undefined (notice fields, event, timeout owner, deferred pass) | Define them |
| IR-15 | 🟡 | M15 depends on M12, which is `needs-info` | M15 v1 wires NoExtendedAccess; a follow-up ticket adds M12 |
| IR-16 | 🟡 | M11 gaps: busy error, lock scope, factory, DownloadLimits, status mapping, link channel, and the second writer to `.staging/` | Specify them; M12 returns URLs only |
| IR-17 | 🟡 | RuntimeContext has no clock or cancel API; one token per process | Clock Protocol, CancelToken methods, `for_job()` |
| IR-18 | 🟡 | Entry functions and package names are missing | Signature lines and a names table |
| IR-19 | 🟡 | M15 has no conversion table, no status rules, and no rebuild rule | Add all three |
| IR-20 | 🟡 | M13 pickles a callable into a child process | The child parses; the parent chunks and logs |
| IR-21 | 🟡 | M13 rules are undefined (text magic, pages, headings, OCR model, EPUB) | Specify them |
| IR-22 | 🟡 | Risk mitigations are missing from module sections (SSRF, caps, fencing, delete retry) | Put each into its owning module |
| IR-23 | 🟡 | Defaults are missing; M03 has two retry settings | A settings table; one retry setting |
| IR-24 | 🟡 | Shared Definitions are inconsistent (corpus name, slug algorithm, fingerprint, two DOIs) | `slugify` in M02 and exact rules |
| IR-25 | 🟡 | Launcher gaps: web start script, dispatch, uv install, env paths, UTF-8 | `rag-forge-web`, dispatch in M01, exact env vars, `PYTHONUTF8=1` |
| IR-26 | 🟡 | Hashes depend on the OS (CRLF); no secret patterns | LF-normalised hashing, `.gitattributes`, a pattern list |
| IR-27 | 🟡 | M01 checks itself recursively; agent-log ordering; scaffold rule | A clean sample repo fixture, `pending` acceptance, a `new-module` command |
| IR-28 | 🟡 | Ruff S603 and S607 have no escape | Named per-file ignores, `sys.executable` |
| IR-29 | 🟡 | `py.typed` is missing; INP001 fires on tests | Add `py.typed`; ignore INP001 in tests |
| IR-30 | 🟡 | M04 fake engine, model registration and tokenizer are undefined | A hashing fake, registration arguments, the tokenizers library |
| IR-31 | 🟡 | M05 hash input, repair rule and fallback algorithm are undefined | Define them |
| IR-32 | 🟡 | Libraries are not chosen; versions are not aligned across modules | A library table and root constraints |
| IR-33 | 🟡 | M12 selector schema and portal flow are undefined | Define before ticket 12 leaves `needs-info` |
| IR-34 | 🟡 | M01 lacks checks for clean-copy, a tampered golden list and re-provisioning | Add the checks; clean-copy copies only tracked files |
| IR-35 | 🟢 | Five acceptance sentences don't match their contracts | Correct them |
| IR-36 | 🟢 | M09 Web General status, Stack Exchange sites, and M17 routes and token are open | State them |

## Codebase Details (CD)

| ID | Sev | Finding | Fix proposed |
|----|-----|---------|-------------|
| CD-1 | 🔴 | The shared-state rule rejects ConfigDict, list `__all__`, NewType, aliases, TypeVar, a dict `DEPTH_BUDGETS` and module-level apps | Class-keyword model config, tuple `__all__`, PEP 695, MappingProxyType, app factories |
| CD-2 | 🔴 | M01 fails its own folder-literal rule | Exempt M01 |
| CD-3 | 🔴 | No `py.typed`, so cross-module imports fail mypy; mypy and pytest config discovery is ambiguous | Add `py.typed`; pass explicit `--config-file`, `-c` and `--rootdir` |
| CD-4 | 🔴 | S603, BLE001, FBT003 and S311 block required code | Named per-file ignores; `secrets.SystemRandom` |
| CD-5 | 🔴 | INP001, ARG002, PLR0913, S105 and S106 fire in tests and fakes | Extend the tests ignores; fakes subclass their Protocol with `@override` |
| CD-6 | 🔴 | CRLF breaks hashes and `run.sh`; executable bit; `.command` working directory; bash 3.2 | `.gitattributes`, the hash definition, `chmod +x`, `cd "$(dirname "$0")"` |
| CD-7 | 🟡 | MCP hosts don't get the launcher env vars; `chcp` writes to stdout | Paths come from PortablePaths; `chcp >nul`; an explicit snippet env |
| CD-8 | 🟡 | "Placeholder" pins contradict `==`; Ruff rule drift; hatchling unpinned; no lock check | Exact pins, pinned hatchling, a LOCK_DRIFT rule |
| CD-9 | 🟡 | uv may use a system Python; the installer edits PATH; venv location; a moved folder | `UV_PYTHON_PREFERENCE=only-managed`, `UV_UNMANAGED_INSTALL`, `UV_NO_CONFIG`, `.runtime/venv`, the path recorded in `platform.txt` |
| CD-10 | 🟡 | Windows redirected stdout isn't UTF-8 | `PYTHONUTF8=1` |
| CD-11 | 🟡 | Typing: RuntimeContext as a Pydantic model, settable Protocol attributes, untyped `data`, `ContextManager` | Frozen dataclasses, `@property` members, JsonValue, `AbstractContextManager`, pydantic-mypy settings |
| CD-12 | 🟡 | M16, M17 and M18 depend on undeclared types; the reader can't take an embedder; DownloadLimits undefined | ConfigureLlm command in M15, M15-owned handoff types, a reader factory, DownloadLimits |
| CD-13 | 🟡 | No naming rule for distributions; import mapping; M01 runtime dependencies | A names table, `packages_distributions()`, `stdlib_module_names` |
| CD-14 | 🟡 | `runtime_config.example.yaml` doesn't match the plan | Rewrite the file |
| CD-15 | 🟡 | M12 config doesn't match the existing schema (`adapter`, `min`/`max`); clean-copy leaks endpoints | Keep the existing schema; clean-copy copies only tracked files |
| CD-16 | 🟡 | ADR-0002, 0003 and 0004 contradict the plan; ADR-0005 missing | Amend them and add ADR-0005 |
| CD-17 | 🟡 | The tree has no Create, Modify or Delete marks | Mark every path |
| CD-18 | 🟡 | FTS5 tokenizer, MATCH escaping and RRF are missing | `unicode61 remove_diacritics 2`, quoted tokens, k=60, 50 per arm |
| CD-19 | 🟡 | The listed libraries can't read EPUB; pages are undefined for flowing text | zipfile with selectolax for the OPF; 3,000 characters per page; strict UTF-8 |
| CD-20 | 🟡 | pdfium repairs truncated PDFs; no heading source | A trailer check; headings from the PDF outline |
| CD-21 | 🟡 | A callable can't be pickled into the child process; fork on Linux | Chunk in the parent; spawn on every OS |
| CD-22 | 🟡 | The model is about 470 MB; custom registration; E5 prefixes; offline flag; token counting | Correct the size; give arguments, prefixes, `local_files_only` and `tokenizers` |
| CD-23 | 🟡 | RapidOCR ships no Latin model; opencv needs libGL on Linux | Record model URLs and SHA-256 values; a doctor check for libGL |
| CD-24 | 🟡 | Unpaywall won't resolve an arXiv DataCite DOI | Use a recorded PLOS ONE article |
| CD-25 | 🟡 | The tree's corpus name contradicts the file-safe name | Correct the tree |
| CD-26 | 🟡 | No SSE library or thread handoff is chosen | sse-starlette, a queue drained by the endpoint, TrustedHostMiddleware |
| CD-27 | 🟡 | DOI prefixes, two DOIs in a group, glossary order | More prefixes, a tie-break rule, glossary order |
| CD-28 | 🟢 | Unused ignores; Ruff `src`; runtime base classes; EXE002; A002 | Fix the config |
| CD-29 | 🟢 | sqlite-vec platform coverage and extension loading | Doctor check; state the supported platforms |
| CD-30 | 🟢 | PID recovery duplicates filelock | Use `FileLock(timeout=0)` |
| CD-31 | 🟢 | markdownify's default heading style; double parsing | `heading_style=ATX`; state each library's job |
| CD-32 | 🟢 | ruamel and tomlkit comment traversal; GitIgnoreSpec | Specify them |
| CD-33 | 🟢 | Wrong reason given for dropping Pyright; stale `.gitignore` entries | Correct both |
| CD-34 | 🟢 | Counts, path list, retry duplication, browser size, glossary drift | Correct them |

## Style (SY2)

| ID | Sev | Finding |
|----|-----|---------|
| SY2-1 | 🔴 | The `gate tree-hash` verb can't be reached through the launcher |
| SY2-2 | 🔴 | The writer table lists M16 and M17 as M14 readers |
| SY2-3 | 🔴 | The corpus file name contradicts the file-safe rule |
| SY2-4 | 🔴 | Package, distribution and script names are undefined or inconsistent |
| SY2-5 | 🔴 | Outcome and status words differ between modules |
| SY2-6 | 🔴 | M13 sample count and check count disagree |
| SY2-7 | 🔴 | M01 fails its own gate |
| SY2-8 | 🟡 | Section order varies; instructions sit inside contracts |
| SY2-9 | 🟡 | Conditional or placeholder decisions (versions, model registration, libraries) |
| SY2-10 to SY2-19 | 🟡 | Acceptance sentences use code identifiers or jargon; counts that don't add up (M02, M15, M01, M07) |
| SY2-20 | 🟡 | Acceptance lists are paragraphs, not numbered lists |
| SY2-21 | 🟡 | No module summary table for Slack and Kanban |
| SY2-22 to SY2-24 | 🟡 | Manual-check labels; the RUNTIME LOG line; missing negative checks |
| SY2-25 to SY2-31 | 🟡 | Glossary terms unused or drifting (Primary Open Source, Extended Source Endpoint, Staged Artifact Lease, AI and LLM, retry settings, budget terms, fallback names) |
| SY2-32 to SY2-38 | 🟡 | Undefined types, rule terms, vocabulary values, slug, the `?` notation, M07 key optionality, M12 config ambiguity |
| SY2-39 | 🟡 | Overlong sentences (M10, M11, M12, M14, rule 9) |
| SY2-40 | 🟡 | Rule 4 forbids conversions that M16 and M17 must do |
| SY2-41 | 🟡 | M16 command syntax is incomplete; escaped quotes in a check |
| SY2-42 to SY2-51 | 🟢 | Wording drift, the 40-line limit, a repeated clause, an undefined rule name, the "nothing" verb, tree gaps, macOS commands, heading forms, M17 manual steps, exit codes |
