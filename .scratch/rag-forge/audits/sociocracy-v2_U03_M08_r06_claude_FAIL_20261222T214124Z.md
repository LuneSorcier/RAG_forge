# Audit Report — U03 — M08 (Round 6)

- **Timestamp (UTC):** 20261222T214124Z
- **Auditor Engine:** `claude`
- **Effective Verdict:** **FAIL**
- **Auditor Raw `overall_pass`:** `False`

## Audit Gates

- zero_comments_and_lint: FAIL — FAIL only because the full `run.bat gate` did not exit 0. The orchestrator recorded exit 124 after 1800s, the fourth timeout in a row (rounds 3 to 6). I found no M08 defect. My scoped `rag-forge-gate check M08` returned `GATE: PASS (0 problems in 844 files)`, exit 0, in 58s. A tokenizer and AST scan of all 22 M08 Python files found no comments, docstrings, functions over 40 lines, files over 300 lines, skipped tests, `noqa` or `type: ignore`.

Timeout cause: not proven, because the output does not name the stage that was running. The builder's r5 log reports earlier full runs of 1679s to 1789s, which leaves almost no margin under 1800s; I did not re-measure those. The computer was also busy during this audit: 61% CPU load and about 2.4 GB of 16 GB memory free, with finance_orchestrator, finance_controller `scripts/gate.py --all` and bourbon_orchestrator running. The limit is the default argument `timeout_seconds: int = 1800` of `run_launcher` in `orchestrator/rag_orchestrator/lib/rag_forge_ops.py:30`, outside this repository. I did not run the full gate, as instructed.
- folder_isolation: PASS — PASS. `git diff --name-only ecdfc3a HEAD` shows changes only under modules/M08_book_archive_harvesters/ and in the exempt U03 audit reports. No locked module changed, and uv.lock and tests/acceptance.golden.txt are unchanged. The round 5 fix commit d5aebb3 added only one agent log. The Scope-Lock Precheck is PASS, and git status was clean after my checks.
- contract_and_edge_cases: FAIL — FAIL only because this gate requires every automated check to exit 0, and the full `run.bat gate` exited 124. I found no blocking code defect.

Ticket requirements, checked in source and tests:
- Open Library requests `ia`, `edition_count` and `ratings_average`. Public works get Archive.org PDF and details links.
- Results sort by edition_count descending with a stable sort, so ties keep their order. Missing, boolean and negative counts are treated as 0.
- Long terms are shortened while the `language:<iso3>` filter is kept, including `language:rus`.
- Internet Archive uses /advancedsearch.php with output=json, rows, fl[] and `sort[]=downloads desc`. It validates `response` as an object and `response.docs` as a list, so damaged answers become errors.
- Tests cover successful searches, tie order, malformed payloads and punctuation-only terms.

My run of the M08 tests gave 47 passed. The orchestrator's `run.bat verify M08` passed 7/7. New this round: I sent one neutral query to each live service using the same parameters as the code. Both returned HTTP 200. Internet Archive accepted the comma-separated fl[] list and the downloads sort, and returned `response.docs`; Open Library returned `docs`.

Non-blocking, carried over from earlier rounds: brackets are removed even from short terms, and terms of 5 tokens or fewer keep a trailing operator (`a b AND` stays `a b AND`).
- dual_logs_verified: PASS — PASS. agent-logs/U-20261222T205730Z-U03-r5.md is the newest-sorting M08 log and has all 7 required headings. Its Source Tree Hash 372e602af107d9b58699eb21fd48ed7d63cab99421df07e215b7158b2aac7523 equals the value I recomputed with `rag-forge-gate tree-hash M08`. The trace app-runtime-logs/2026-12-22/20261222T213701Z-selftest-4c47.jsonl parses as 67 valid JSON lines, 19 of which mention M08. A search for common key and bearer-token patterns found nothing, and the acceptance check for the test key passed.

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
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-22\20261222T213701Z-selftest-4c47.jsonl
M08 ACCEPTANCE: PASS (7/7 checks)
Checked 118 packages in 1.21s
```

## Fix Prompt (if FAIL)

U03 round 6: no M08 code defect was found. The only blocker is that the full `run.bat gate` timed out for the fourth round running (exit 124 after 1800s), so there is no passing full-gate result for this commit. Another code or log-only fix turn will not solve this. Stop the automatic fix loop and ask the user for a decision.

Do NOT change any source, test, fixture or config file, and do NOT touch locked modules or tests/acceptance.golden.txt. Do not skip, shorten or weaken tests to save time.

1. Ask the user to choose one or both of these:
   a. Raise the RAG orchestrator's time limit for `run.bat gate`, for example to 3600s. It is the default argument `timeout_seconds: int = 1800` of `run_launcher` in C:\Users\augustto310436\00_APPS_AUGUSTTO\orchestrator\rag_orchestrator\lib\rag_forge_ops.py line 30. The `timeout_seconds` values in that folder's config.json appear to control the AI engine turns, not this check, so changing only those is unlikely to help. The running orchestrator must be restarted to load a code change.
   b. Pause the other projects' jobs (finance_orchestrator, finance_controller `scripts/gate.py --all`, bourbon_orchestrator) while the RAG gate runs.
   Do not stop processes you did not start, and do not edit the orchestrator without the user's approval. It is outside this repository.
2. After that decision is applied, have the orchestrator run `.\run.bat gate` once on the current commit and let it finish. Record the real exit code and duration.
3. If it prints `GATE: PASS` and exits 0, no source change is needed. The log modules/M08_book_archive_harvesters/agent-logs/U-20261222T205730Z-U03-r5.md already matches source tree hash 372e602af107d9b58699eb21fd48ed7d63cab99421df07e215b7158b2aac7523. If the workflow requires a log for this turn, add U-<UTC>-U03-r6.md with all 7 M01 headings, the recomputed hash and the real gate result.
4. If it finishes with a reported violation, fix it only if it is inside modules/M08_book_archive_harvesters/. Report anything in a locked module to the user.
5. If it still times out with the higher limit, report that to the user with the slow-test timings already in the r5 log. Speeding up M15 or M01 needs its own ticket, because both are locked here.

The full gate must exit 0 before the next audit.

## Non-Coder Test Checklist

Open PowerShell and go to the project folder first:
   cd C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge

TEST 1 - Full quality check (this is the one still missing)
1. Wait for the finance and bourbon projects' automated jobs to finish, or pause them if you are happy to. Close other heavy programs.
2. Paste: .\run.bat gate
3. Let it finish. It can take more than 30 minutes on a busy computer. Running it yourself avoids the orchestrator's 30-minute limit.
4. Expect: GATE: PASS
5. Paste: $LASTEXITCODE
6. Expect: 0
Note: the orchestrator must still record its own passing run. If it keeps timing out, its 1800-second limit needs to be raised.

TEST 2 - Normal acceptance check (valid input, passes today)
1. Paste: .\run.bat verify M08
2. Expect seven [PASS] lines and: M08 ACCEPTANCE: PASS (7/7 checks)
3. This also covers an Internet Archive outage and a damaged Open Library answer.

TEST 3 - Quality check for this module only (passes today, took about 1 minute)
1. Paste: .\run.bat gate check M08
2. Expect: GATE: PASS

TEST 4 - Valid search that excludes a word (passes today)
1. Paste:
   .\.runtime\venv\Scripts\python.exe -c "from m08_books_archives.parsing import normalize_search_term as n; print(n('sociocracy governance AND NOT corporate finance handbook'))"
2. Expect: sociocracy governance AND NOT corporate

TEST 5 - Invalid search text, only punctuation (passes today)
1. Paste:
   .\.runtime\venv\Scripts\python.exe -c "from m08_books_archives.parsing import normalize_search_term as n; print(repr(n('() : ;')))"
2. Expect: '' (empty, so no search is sent).

TEST 6 - All automated tests of this module, including damaged Internet Archive answers (passes today)
1. Paste: .\.runtime\venv\Scripts\python.exe -m pytest -q modules/M08_book_archive_harvesters/tests
2. Expect: 47 passed, with no failures.
