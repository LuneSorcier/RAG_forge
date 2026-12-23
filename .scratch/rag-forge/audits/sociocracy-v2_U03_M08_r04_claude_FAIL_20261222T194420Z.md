# Audit Report — U03 — M08 (Round 4)

- **Timestamp (UTC):** 20261222T194420Z
- **Auditor Engine:** `claude`
- **Effective Verdict:** **FAIL**
- **Auditor Raw `overall_pass`:** `False`

## Audit Gates

- zero_comments_and_lint: FAIL — FAIL only because the full `run.bat gate` did not exit 0: the orchestrator recorded exit 124 after 1800s, for the second round running. I found no M08 defect. My scoped `rag-forge-gate check M08` returned `GATE: PASS (0 problems in 840 files)`, exit 0, in 56s. A tokenizer and AST scan of all M08 Python files found no comments, no docstrings, no function over 40 lines and no file over 300 lines.

Timeout cause: not proven, because the timeout output does not name the stage that was running. The evidence suggests a slow or loaded machine rather than an M08 hang: all 47 M08 tests passed in 12s, even alongside my other checks. During this audit CPU load was 38% and about 2.7 GB of 16 GB memory was free. Another project's jobs were also running (`finance_orchestrator` and `finance_controller` `scripts/gate.py --all`). That gate process started at 16:40:28 local time, so it is not itself shown to have overlapped the timed-out run. I did not run the full gate or other modules' tests.
- folder_isolation: PASS — PASS. `git diff --name-only ecdfc3a HEAD` lists only files under modules/M08_book_archive_harvesters/ and the exempt U03 audit reports in .scratch/rag-forge/audits/. No locked module changed, and tests/acceptance.golden.txt is unchanged. The round 3 fix added only one agent log. The Scope-Lock Precheck is PASS, and the working tree was clean after my checks.
- contract_and_edge_cases: FAIL — FAIL only because this gate requires every automated check to exit 0, and the full `run.bat gate` exited 124. I found no blocking code defect.

Ticket requirements, checked in source and tests:
- Open Library requests `ia`, `edition_count` and `ratings_average`. Public works get Archive.org PDF and details links.
- Results sort by edition_count descending with a stable sort, so ties keep their order. Missing, boolean and negative counts are treated as 0.
- Long terms are shortened while `language:rus` is kept.
- Internet Archive uses /advancedsearch.php with output=json, rows, fl[] and `sort[]=downloads desc`. It validates `response` as an object and `response.docs` as a list.
- Tests cover successful searches, malformed payloads, quotes, boolean operators and length limits.

My run of the M08 tests gave 47 passed. The orchestrator's `run.bat verify M08` passed 7/7.

Non-blocking, carried over from earlier rounds: brackets are removed even from short terms, and terms of 5 tokens or fewer keep a trailing operator (`a b AND` stays `a b AND`).
- dual_logs_verified: PASS — PASS. agent-logs/U-20261222T190630Z-U03-r3.md is the newest-sorting M08 log and has all 7 required headings. Its Source Tree Hash 372e602af107d9b58699eb21fd48ed7d63cab99421df07e215b7158b2aac7523 equals the value I recomputed with `rag-forge-gate tree-hash M08`. The trace app-runtime-logs/2026-12-22/20261222T194025Z-selftest-b56b.jsonl parses as 67 valid JSON lines and includes M08 events. A search for two common key patterns found nothing, and the acceptance check for the test key passed.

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
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-22\20261222T194025Z-selftest-b56b.jsonl
M08 ACCEPTANCE: PASS (7/7 checks)
Checked 118 packages in 1.46s
```

## Fix Prompt (if FAIL)

U03 round 4: no M08 code defect was found. The only blocker is that the full `run.bat gate` timed out again (exit 124 after 1800s), so there is no passing full-gate result for this commit. Another code or log-only fix turn will not solve this.

Do NOT change any source, test, fixture or config file, and do NOT touch locked modules or tests/acceptance.golden.txt. Do not skip, shorten or weaken tests to save time.

1. Tell the user this needs their decision: either pause the other project's jobs (`finance_orchestrator` and `finance_controller` `scripts/gate.py --all` were running during this audit), or raise the RAG orchestrator's 1800s gate limit, which is outside this repository. Do not stop processes you did not start, and do not edit the orchestrator without the user's approval.
2. Once the machine is quiet or the limit is raised, run `.\run.bat gate` once and let it finish. Record the real exit code and duration.
3. If it prints `GATE: PASS` and exits 0, no source change is needed. The log modules/M08_book_archive_harvesters/agent-logs/U-20261222T190630Z-U03-r3.md already matches source tree hash 372e602af107d9b58699eb21fd48ed7d63cab99421df07e215b7158b2aac7523. If the workflow requires a log for this turn, add U-<UTC>-U03-r4.md with all 7 M01 headings, the recomputed hash and the real gate result.
4. If it is still too slow, find the slow stage. Run pytest per module with `--durations=10`, starting with M15 and M01, which the round 3 audit measured as slow: `.\.runtime\venv\Scripts\python.exe -m pytest -q --durations=10 modules/M15_pipeline_orchestrator/tests`. Report the module, test and timing to the user. Do not edit a locked module.

The orchestrator must then re-run the full gate and get exit 0 before the next audit.

## Non-Coder Test Checklist

Open PowerShell and go to the project folder first:
   cd C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge

TEST 1 - Full quality check (this is the one still missing)
1. Wait for the finance project's automated jobs to finish, or pause them if you are happy to. Close other heavy programs.
2. Paste: .\run.bat gate
3. Let it finish. It can take more than 30 minutes on a busy computer.
4. Expect: GATE: PASS
5. Paste: $LASTEXITCODE
6. Expect: 0

TEST 2 - Normal acceptance check (valid input, passes today)
1. Paste: .\run.bat verify M08
2. Expect seven [PASS] lines and: M08 ACCEPTANCE: PASS (7/7 checks)
3. This also covers an Internet Archive outage and a damaged Open Library answer.

TEST 3 - Quality check for this module only (passes today)
1. Paste: .\run.bat gate check M08
2. Expect: GATE: PASS

TEST 4 - Valid search that excludes a word
1. Paste:
   .\.runtime\venv\Scripts\python.exe -c "from m08_books_archives.parsing import normalize_search_term as n; print(n('sociocracy governance AND NOT corporate finance handbook'))"
2. Expect: sociocracy governance AND NOT corporate

TEST 5 - Invalid search text, only punctuation
1. Paste:
   .\.runtime\venv\Scripts\python.exe -c "from m08_books_archives.parsing import normalize_search_term as n; print(repr(n('() : ;')))"
2. Expect: '' (empty, so no search is sent).

TEST 6 - All automated tests of this module, including damaged Internet Archive answers (passes today)
1. Paste: .\.runtime\venv\Scripts\python.exe -m pytest -q modules/M08_book_archive_harvesters/tests
2. Expect: 47 passed, with no failures.
