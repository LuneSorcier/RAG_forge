# 09: M09 Community and Web Harvesters

Status: ready-for-agent
Blocked by: 01, 02, 06
Golden SHA-256: 65535b13c341f20b6dc806ab07e3ee3a988d46b3f966256b0a94d8e306c0922b

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M09 — Community and Web Harvesters". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

**Scope note:** Web General: until the owner decides risk R-11 (search backend and keys), build only the skipped-as-not-configured path for it. Stack Exchange and Reddit are fully in scope.

## What to build

Provider adapters for Stack Exchange, Reddit (which needs OAuth app credentials) and Web General. Each reports "skipped as not configured" without its credentials.

- **Rules:** 
  - **Stack Exchange** searches each site in `stack_exchange_sites`.
  - **Web General** is open risk R-11: the search backend and its keys are the owner's decision. Until then, it always reports skipped as not configured.

## Interface

- **Folder:** `modules/M09_community_web_harvesters/`, package `m09_community_web`
- **Depends On:** M02, M06.
- **Input Contract:** settings sections `providers.community` and `harvest`; `HarvestQuery`.
- **Output Contract:** 
  - **Entry function:** `api.community_web_providers(context) -> tuple[HarvestProvider, ...]`.
  - **Commands:** `rag-forge-m09 record-fixtures` and `self-test`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M09 ACCEPTANCE: PASS (6/6 checks)`.

- **Command:** `run.bat verify M09`.
- **Checks (6):**
  1. `[PASS] Stack Exchange: 10 of 10 recorded answers read correctly`
  2. `[PASS] Reddit with test credentials: 5 of 5 recorded threads read correctly`
  3. `[PASS] Reddit without credentials is skipped as not configured`
  4. `[PASS] Web General without a search service address is skipped as not configured`
  5. `[PASS] All automated tests of this module passed`
  6. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M09 ACCEPTANCE: PASS (6/6 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M09 community_web_harvesters`.
- [ ] Before writing code, the check sentences above are committed, one per line in this order, as `modules/M09_community_web_harvesters/tests/acceptance.golden.txt`. `run.bat verify M09` refuses to run if that file changes.
- [ ] `run.bat gate check M09` ends with `GATE: PASS`.
- [ ] `run.bat verify M09` ends with `M09 ACCEPTANCE: PASS (6/6 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M09_community_web_harvesters/agent-logs/09-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M09`.

## Comments
