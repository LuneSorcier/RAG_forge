# 01: M01 Quality Gate and Workspace Guard

Status: ready-for-agent
Blocked by: none
Golden SHA-256: 9041ba32f41a6c06dd8b2e712632f268645afb4093cce1230a1e32dab3c5dfc3

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M01 — Quality Gate and Workspace Guard". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Bootstraps the portable runtime through the launchers, dispatches launcher verbs, scaffolds new modules, enforces every rule in Deliverable 2C, judges acceptance, and makes clean copies.

- **Rules:** - **Self-test fixture.** M01's self-test runs every rule against a small clean sample repository in `tests/fixtures/clean_repo/`, then plants one violation per rule. It never runs the gate on the real repository, so it cannot call itself.
  - **`new-module`:**
    - creates the folder layout in Deliverable 1;
    - creates the pyproject from template 2B;
    - creates an empty golden file;
    - creates the seed agent-log entry, with `Acceptance Result: pending`.
  - **`clean-copy`** copies only files that git would track (not matched by `.gitignore`), then creates the empty runtime folders. Knowledge Packs, secrets, operator endpoint files, caches and logs are therefore never copied. It ends by printing `Knowledge Packs are not copied. Copy a pack folder separately to share it.`

## Interface

- **Folder:** `modules/M01_quality_gate_and_workspace_guard/`, package `m01_quality_gate`
- **Depends On:** none (runtime libraries: pydantic, pathspec, tomlkit, ruamel.yaml).
- **Input Contract:** `GateRequest(repo_root: Path, module_ids: tuple[str, ...])` (empty means all); `AcceptRequest(repo_root: Path, module_ids: tuple[str, ...])`; `NewModuleRequest(repo_root: Path, module_id: str, slug: str)`.
- **Output Contract:** - **Entry functions:** `api.main() -> None` serves both `rag-forge-gate` and `rag-forge-m01`.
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

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M01 ACCEPTANCE: PASS (22/22 checks)`.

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

## Definition of done

- [ ] First step: create the M01 folder layout by hand matching Deliverable 1 (M01 provides `run.bat gate new-module` for M02-M18).
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M01_quality_gate_and_workspace_guard/tests/acceptance.golden.txt`. `run.bat verify M01` refuses to run if that file changes.
- [ ] `run.bat gate check M01` ends with `GATE: PASS`.
- [ ] `run.bat verify M01` ends with `M01 ACCEPTANCE: PASS (22/22 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M01_quality_gate_and_workspace_guard/agent-logs/01-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M01`.

## Comments
