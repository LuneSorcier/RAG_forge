# 08: M08 Book and Archive Harvesters

Status: ready-for-agent
Blocked by: 01, 02, 06
Golden SHA-256: 546944204030f615cf887052add744244188fe9e38b903c9a3521764ba26ca62

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M08 — Book and Archive Harvesters". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Provider adapters for Open Library and Internet Archive.

- **Rules:** Internet Archive download links are kept only for files whose format is PDF, EPUB or plain text.

## Interface

- **Folder:** `modules/M08_book_archive_harvesters/`, package `m08_books_archives`
- **Depends On:** M02, M06.
- **Input Contract:** settings section `harvest`; `HarvestQuery`.
- **Output Contract:** 
  - **Entry function:** `api.book_archive_providers(context) -> tuple[HarvestProvider, ...]`.
  - **Commands:** `rag-forge-m08 record-fixtures` and `self-test`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M08 ACCEPTANCE: PASS (6/6 checks)`.

- **Command:** `run.bat verify M08`.
- **Checks (6):**
  1. `[PASS] Open Library: 10 of 10 recorded results read correctly, with ISBNs`
  2. `[PASS] Internet Archive: 8 of 8 recorded results read correctly, with download links`
  3. `[PASS] An Internet Archive outage leaves the Open Library results intact`
  4. `[PASS] A damaged recorded answer from Open Library is marked as an error, and Internet Archive results are kept`
  5. `[PASS] All automated tests of this module passed`
  6. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M08 ACCEPTANCE: PASS (6/6 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M08 book_archive_harvesters`.
- [ ] Before writing code, the check sentences above are committed, one per line in this order, as `modules/M08_book_archive_harvesters/tests/acceptance.golden.txt`. `run.bat verify M08` refuses to run if that file changes.
- [ ] `run.bat gate check M08` ends with `GATE: PASS`.
- [ ] `run.bat verify M08` ends with `M08 ACCEPTANCE: PASS (6/6 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M08_book_archive_harvesters/agent-logs/08-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M08`.

## Comments
