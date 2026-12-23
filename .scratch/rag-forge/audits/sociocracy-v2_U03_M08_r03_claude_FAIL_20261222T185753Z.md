# Audit Report — U03 — M08 (Round 3)

- **Timestamp (UTC):** 20261222T185753Z
- **Auditor Engine:** `claude`
- **Effective Verdict:** **FAIL**
- **Auditor Raw `overall_pass`:** `False`

## Audit Gates

- zero_comments_and_lint: FAIL — FAIL only because the required full `run.bat gate` did not exit 0: the orchestrator recorded exit 124 after 1800s. No lint, comment, type or size problem was found in M08. My scoped `rag-forge-gate check M08` returned `GATE: PASS (0 problems in 838 files)`, exit 0, in 88s. ruff check and ruff format were clean. A tokenizer and AST scan of the M08 Python files found no comments, docstrings or functions over 40 lines. The largest files are test_u03_ranked_book_search.py (291 lines) and parsing.py (288 lines).

Timeout diagnosis: the evidence points to a slow or loaded machine, not an M08 hang, but this is not proven because the timeout output does not name the stage that was running. All 47 M08 tests passed in 12s. The only other modules that reference M08 are M01 and M15. M01's 28 tests passed in 146s. In M15, 9 of 10 test files passed. test_pipeline.py exceeded my 150s limit when run as a whole, but its 15 tests all passed one at a time, taking 35s to 149s each. During my checks CPU load was about 46%, only about 2.5 GB of 16 GB memory was free, and another project's orchestrator was running. My parallel runs added to that load. I did not run the other modules' tests or the full gate. M15 runs also printed a `Windows fatal exception: access violation` trace from the pypdfium2 import in locked M13. The tests continued and passed, and it does not involve M08.
- folder_isolation: PASS — PASS. `git diff --name-only ecdfc3a HEAD` shows only files under modules/M08_book_archive_harvesters/ and the exempt U03 audit reports in .scratch/. No locked module was changed, and tests/acceptance.golden.txt is unchanged. The Scope-Lock Precheck is PASS. The working tree was still clean after my checks.
- contract_and_edge_cases: FAIL — FAIL only because this gate requires every automated check to exit 0, and the full `run.bat gate` exited 124. I found no blocking code defect.

The round 2 defect is fixed: `sociocracy governance AND NOT corporate finance handbook` now gives `sociocracy governance AND NOT corporate`, and `sociocracy AND NOT holacracy AND consent decision` gives `sociocracy AND NOT holacracy`. Tests cover AND NOT, OR NOT, a dangling AND NOT, NOT NOT, AND OR and OR OR, plus both provider requests. In 60,000 random inputs, normalize_search_term never exceeded 120 characters, never left an odd number of quotes, and was always idempotent.

Ticket requirements are met: `ia`, `edition_count` and `ratings_average` are requested; public works get Archive.org PDF and details links; edition ranking is descending with stable ties; `language:rus` is preserved; Internet Archive uses /advancedsearch.php with strict response.docs validation. One live request with the same comma-separated `fl[]` and `sort[]` returned valid response.docs. `run.bat verify M08` passed 7/7.

Non-blocking, carried over from round 2: brackets are removed even from short terms, and terms of 5 tokens or fewer keep a trailing operator (`a b AND` stays `a b AND`).
- dual_logs_verified: PASS — PASS. agent-logs/U-20261222T180001Z-U03-r2.md is the newest-sorting M08 log and has all 7 required headings. Its Source Tree Hash 372e602af107d9b58699eb21fd48ed7d63cab99421df07e215b7158b2aac7523 equals the value I recomputed with compute_module_tree_hash. The trace app-runtime-logs/2026-12-22/20261222T183615Z-selftest-8b8e.jsonl parses as 67 valid JSON lines, 19 of them from M08. My search for common key and token patterns found nothing, and the acceptance check for the test key passed.

## Orchestrator Scope-Lock Precheck

PASS — Zero locked modules touched, zero forbidden outside logic files, zero secret files staged.

## Automated Repo Checks

### `run.bat gate` -> FAIL (exit 124)
```text
Command timed out after 1800s: Command '['cmd', '/c', 'run.bat', 'gate']' timed out after 1800 seconds
```

### `run.bat verify M08` -> PASS
```text
[PASS] Open Library: 10 of 10 recorded results read correctly, with ISBNs
[PASS] Internet Archive: 8 of 8 recorded results read correctly, with download links
[PASS] An Internet Archive outage leaves the Open Library results intact
[PASS] A damaged recorded answer from Open Library is marked as an error, and Internet Archive results are kept
[PASS] An Open Library search in Russian asks for Russian-language books (code "rus")
[PASS] All automated tests of this module passed
[PASS] The run log has entries from this module and does not contain the test key
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-22\20261222T183615Z-selftest-8b8e.jsonl
M08 ACCEPTANCE: PASS (7/7 checks)
Checked 118 packages in 2.10s
```

## Fix Prompt (if FAIL)

U03 round 3: no M08 code defect was found. The only blocker is that the full `run.bat gate` timed out (exit 124 after 1800s), so there is no passing full-gate result for this commit.

Do NOT change any source, test, fixture or config file, and do NOT touch locked modules or tests/acceptance.golden.txt. Do not skip, shorten or weaken tests to save time.

1. Check whether other heavy jobs are running on this machine (another project's orchestrator was running during the audit). Do not stop processes you did not start; wait until they are idle or ask the user.
2. Run `.\run.bat gate` once, with nothing else heavy running, and with a limit longer than 1800s if the caller allows it. The orchestrator's own 1800s limit is outside this repository, so changing it is a decision for the user.
3. If it prints `GATE: PASS` and exits 0, stop. The current log modules/M08_book_archive_harvesters/agent-logs/U-20261222T180001Z-U03-r2.md already matches the source tree hash 372e602af107d9b58699eb21fd48ed7d63cab99421df07e215b7158b2aac7523, so no source change is needed. If the workflow requires a log for this turn, add a new U-<UTC>-U03-r3.md with all 7 M01 headings, the recomputed hash and the real gate result.
4. If it times out again, find the slow stage by running pytest one module at a time, for example `.\.runtime\venv\Scripts\python.exe -m pytest -q --durations=10 modules/M15_pipeline_orchestrator/tests`. Start with M15: its test_pipeline.py tests took 35s to 149s each when run separately under load. Report the module, test and timing to the user. Do not edit a locked module.

The orchestrator must then re-run the full gate and get exit 0 before the next audit.

## Non-Coder Test Checklist

Open PowerShell and go to the project folder first:
   cd C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge

TEST 1 - Full quality check (this is the one still missing)
1. Close other heavy programs, or wait for other automated jobs to finish.
2. Paste: .\run.bat gate
3. Let it finish. It can take more than 30 minutes on a busy computer.
4. Expect `GATE: PASS`.
5. Paste: $LASTEXITCODE
6. Expect: 0

TEST 2 - Normal acceptance check (valid input, passes today)
1. Paste: .\run.bat verify M08
2. Expect seven [PASS] lines and `M08 ACCEPTANCE: PASS (7/7 checks)`.
3. This also covers an Internet Archive outage and a damaged Open Library answer.

TEST 3 - Quality check for this module only (passes today)
1. Paste: .\run.bat gate check M08
2. Expect `GATE: PASS`.

TEST 4 - Search that excludes a word (failed in round 2, passes today)
1. Paste:
   .\.runtime\venv\Scripts\python.exe -c "from m08_books_archives.parsing import normalize_search_term as n; print(n('sociocracy governance AND NOT corporate finance handbook'))"
2. Expect: sociocracy governance AND NOT corporate

TEST 5 - Invalid search text, only punctuation (passes today)
1. Paste:
   .\.runtime\venv\Scripts\python.exe -c "from m08_books_archives.parsing import normalize_search_term as n; print(repr(n('() : ;')))"
2. Expect: '' (empty, so no search is sent).

TEST 6 - All automated tests of this module, including damaged Internet Archive answers
1. Paste: .\.runtime\venv\Scripts\python.exe -m pytest -q modules/M08_book_archive_harvesters/tests
2. Expect: 47 passed, with no failures.
