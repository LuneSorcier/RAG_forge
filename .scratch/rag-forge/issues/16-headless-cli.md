# 16: M16 Headless CLI

Status: ready-for-agent
Blocked by: 01, 02, 15
Golden SHA-256: 99ae5c0182d70a7e84d0f5a01ee598478acb1c9f65913dd10e273a95d75f53a2

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M16 — Headless CLI". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Provides the `rag-forge` command-line interface translating CLI arguments into M15 `PipelineCommand`s, rendering pipeline events to the console, and prompting in the terminal for Visible Browser Handoff.

- **Rules:** - **Terminal handoff.** The prompt waits for Enter (`done`) or `s` then Enter (`skip`) until `timeout_seconds`, then returns `timed_out`.
  - **Key entry.** The key is read with `getpass` and never echoed.
  - **Invalid depth.** An invalid `--depth` prints "depth must be quick, standard, deep or mariana_deep".
  - **Languages.** `--languages` takes comma-separated codes from `SUPPORTED_LANGUAGES`. An unknown code prints "unknown language code: <code>".

## Interface

- **Folder:** `modules/M16_headless_cli/`, package `m16_cli`
- **Depends On:** M02, M15.
- **Input Contract:** `argv: Sequence[str]` parsed into these subcommands:
  - `rag-forge init`: asks for the AI preset, the model and the key
  - `rag-forge build --prompt "<text>" [--depth quick|standard|deep|mariana_deep] [--mode full_auto|review_plan] [--languages en,ja,ru] [--demo standard|handoff]`
  - `rag-forge resume <topic-slug> [--mode full_auto|review_plan]`
  - `rag-forge confirm <topic-slug> [--uncheck 2,5]`
  - `rag-forge query <topic-slug> "<text>" [--top-k 8]`
  - `rag-forge inspect <topic-slug>`
  - `rag-forge doctor [--provision]`
- **Output Contract:** - **Entry functions:** `api.run_cli(argv: Sequence[str]) -> Literal[0, 1]` and `api.main() -> None` (serves both `rag-forge` and `rag-forge-m16`).
  - **Output:** one console line per event, then the `PipelineResult` as numbered text. A `WarningRaised` event prints `WARNING: <message>`. The last line is `status: <status>`.
  - **Exit codes (`Literal[0, 1]`):** `0` for `completed` or `paused_for_review`, `1` otherwise.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M16 ACCEPTANCE: PASS (10/10 checks)`.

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

## Definition of done

- [ ] First step: run `run.bat gate new-module M16 headless_cli`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M16_headless_cli/tests/acceptance.golden.txt`. `run.bat verify M16` refuses to run if that file changes.
- [ ] `run.bat gate check M16` ends with `GATE: PASS`.
- [ ] `run.bat verify M16` ends with `M16 ACCEPTANCE: PASS (10/10 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M16_headless_cli/agent-logs/16-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M16`.

## Comments
