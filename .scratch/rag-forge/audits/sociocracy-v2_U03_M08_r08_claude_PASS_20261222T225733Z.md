# Audit Report — U03 — M08 (Round 8)

- **Timestamp (UTC):** 20261222T225733Z
- **Auditor Engine:** `claude`
- **Effective Verdict:** **PASS**
- **Auditor Raw `overall_pass`:** `True`

## Audit Gates

- zero_comments_and_lint: PASS — PASS. The orchestrator's full `run.bat gate` now reports `GATE: PASS (0 problems in 847 files)`, which clears the timeout that was the only blocker in round 7. I did not re-run the full gate, as instructed. My scoped `rag-forge-gate check M08` also returned GATE: PASS, exit 0, in about 44s. A tokenizer and AST scan of all 22 M08 Python files found no comments, docstrings, files over 300 lines, functions over 40 lines, `noqa`, `type: ignore`, skip or xfail markers.
- folder_isolation: PASS — PASS. `git diff --name-status ecdfc3a HEAD` lists only files under modules/M08_book_archive_harvesters/ and the exempt U03 audit reports in .scratch/rag-forge/audits/. No locked module changed. uv.lock and tests/acceptance.golden.txt are unchanged. The latest commit 2d4f50f contains no file changes, so the code is the same as in round 7. The Scope-Lock Precheck is PASS, and git status was clean when I checked it at the start of the audit and after the scope check.
- contract_and_edge_cases: PASS — PASS. Both automated checks passed: the full gate and `run.bat verify M08` (7/7). My own run of the M08 tests gave 47 passed, exit 0.

Requirements checked in source and tests:
- Open Library requests `ia`, `edition_count` and `ratings_average`. Public works get Archive.org PDF and details links.
- Results sort by edition_count descending with a stable sort, so ties keep their order. Missing, boolean and negative counts are treated as 0.
- Long terms are shortened while the `language:<iso3>` filter is kept, including `language:rus`.
- Internet Archive uses /advancedsearch.php with output=json, rows, fl[] and `sort[]=downloads desc`, and reads `response.docs`. A wrong type for the payload, `response` or `docs` raises ProviderResponseInvalid and gives an error status.
- Existing test edits follow the authorized endpoint and field changes. The malformed-payload cases were extended, not weakened.

I did not call the live services this round; tests use recorded or stubbed answers. The round 7 report says the round 6 audit found that both services accepted these parameters.

Non-blocking, carried over: brackets are removed even from short terms, and terms of 5 tokens or fewer keep a trailing operator (`a b AND` stays `a b AND`).
- dual_logs_verified: PASS — PASS. agent-logs/U-20261222T214510Z-U03-r6.md is the newest-sorting M08 log and has all 7 required headings. Its Source Tree Hash 372e602af107d9b58699eb21fd48ed7d63cab99421df07e215b7158b2aac7523 equals the value I recomputed with `rag-forge-gate tree-hash M08`. No round 7 log was needed because the source did not change. That log still describes the full gate as timed out and awaiting a user decision; this was true when written and is superseded by the orchestrator's passing run. The trace app-runtime-logs/2026-12-22/20261222T225407Z-selftest-e47e.jsonl parses as 67 valid JSON lines, 19 of which mention M08. A search for common API-key and bearer-token patterns found nothing, and the acceptance check for the test key passed.

## Orchestrator Scope-Lock Precheck

PASS — Zero locked modules touched, zero forbidden outside logic files, zero secret files staged.

## Automated Repo Checks

### `run.bat gate` -> PASS
```text
GATE: PASS (0 problems in 847 files)
Checked 118 packages in 612ms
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
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-22\20261222T225407Z-selftest-e47e.jsonl
M08 ACCEPTANCE: PASS (7/7 checks)
Checked 118 packages in 1.34s
```

## Fix Prompt (if FAIL)

None (audit passed).

## Non-Coder Test Checklist

Open PowerShell and go to the project folder first:
   cd C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge

TEST 1 - Normal acceptance check (valid input)
1. Paste: .\run.bat verify M08
2. Expect seven [PASS] lines and: M08 ACCEPTANCE: PASS (7/7 checks)
3. This also covers an Internet Archive outage, a damaged Open Library answer and a Russian-language search.

TEST 2 - Valid search that excludes a word
1. Paste:
   .\.runtime\venv\Scripts\python.exe -c "from m08_books_archives.parsing import normalize_search_term as n; print(n('sociocracy governance AND NOT corporate finance handbook'))"
2. Expect: sociocracy governance AND NOT corporate

TEST 3 - Invalid search text, only punctuation
1. Paste:
   .\.runtime\venv\Scripts\python.exe -c "from m08_books_archives.parsing import normalize_search_term as n; print(repr(n('() : ;')))"
2. Expect: '' (empty, so no search is sent).

TEST 4 - Ranking, download links and damaged Internet Archive answers
1. Paste: .\.runtime\venv\Scripts\python.exe -m pytest -q modules/M08_book_archive_harvesters/tests
2. Expect: 47 passed, with no failures.

TEST 5 - Quality check for this module only (about 1 minute)
1. Paste: .\run.bat gate check M08
2. Expect: GATE: PASS

TEST 6 - Full quality check (optional, already passed in the orchestrator)
1. Close heavy programs first. Earlier runs took close to 30 minutes or longer on a busy computer.
2. Paste: .\run.bat gate
3. Expect: GATE: PASS
4. Paste: $LASTEXITCODE
5. Expect: 0
