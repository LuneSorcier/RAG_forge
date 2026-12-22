# Audit Report — U03 — M08 (Round 2)

- **Timestamp (UTC):** 20261222T175412Z
- **Auditor Engine:** `claude`
- **Effective Verdict:** **FAIL**
- **Auditor Raw `overall_pass`:** `False`

## Audit Gates

- zero_comments_and_lint: PASS — PASS. A tokenizer and AST scan of every M08 Python file found no comments or docstrings. The largest files are tests/test_u03_ranked_book_search.py (291 lines) and parsing.py (283 lines), both under the 300 limit. The orchestrator's full `run.bat gate` reported `GATE: PASS (0 problems in 836 files)`; I did not re-run it.
- folder_isolation: PASS — PASS. `git diff ecdfc3a HEAD --name-only` lists only paths under modules/M08_book_archive_harvesters/ plus the exempt round 1 audit report in .scratch/. No locked module and no acceptance.golden.txt was changed. The Scope-Lock Precheck is PASS and the working tree was clean after my checks.
- contract_and_edge_cases: FAIL — FAIL, for one regression introduced by the round 1 fix.

What works: `ia`, `edition_count` and `ratings_average` are requested; edition_count ranking is descending and stable; Internet Archive uses /advancedsearch.php with strict response.docs validation; the golden file is untouched. All 46 M08 tests passed when I ran them. Both round 1 findings are fixed for the reported inputs. In a 150,000-input random check, normalize_search_term never returned an odd number of quotes, never exceeded 120 characters, and was always idempotent.

Defect: src/m08_books_archives/parsing.py:193-196 (`_deduplicate_tokens`) drops any operator that follows another operator. That also removes the NOT from a valid `AND NOT`, so on terms of more than 5 tokens an exclusion becomes a requirement. I compared the code before the fix (commit 42cc1dd) with the current code:
- `sociocracy governance AND NOT corporate finance handbook`: before `sociocracy governance AND NOT corporate`; now `sociocracy governance AND corporate finance`.
- `sociocracy AND NOT holacracy AND consent decision`: before `sociocracy AND NOT holacracy consent`; now `sociocracy AND holacracy AND consent`.
Both open_library_request and archive_search_request send the inverted query. No test covers `AND NOT`.

Practical impact: the M05 prompt lines I saw do not ask for boolean queries, so the default path is unlikely to hit this today. However, book_queries is free text, and the result is silently the opposite of what was asked.

Non-blocking: brackets are removed even from short terms, so `(sociocracy OR holacracy) AND governance` loses its grouping; and terms of 5 tokens or fewer are not cleaned of malformed operators, such as a trailing `AND`.
- dual_logs_verified: PASS — PASS. agent-logs/U-20261222T171832Z-U03-r1.md is the newest-sorting M08 log and has all 7 required headings. Its Source Tree Hash 4391e7bd651f65df161c4f870f00b2c0748da4ee0cab2158f531523782b8a8b5 equals the value I recomputed with compute_module_tree_hash. It also lists the two removed fixtures that the previous log omitted. The trace app-runtime-logs/2026-12-22/20261222T174957Z-selftest-ccf9.jsonl parses as 67 valid JSON lines, 19 of them from M08. My search for key, token and email patterns found nothing, and the acceptance check for the test key passed.

## Orchestrator Scope-Lock Precheck

PASS — Zero locked modules touched, zero forbidden outside logic files, zero secret files staged.

## Automated Repo Checks

### `run.bat gate` -> PASS
```text
GATE: PASS (0 problems in 836 files)
Checked 118 packages in 1.36s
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
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-22\20261222T174957Z-selftest-ccf9.jsonl
M08 ACCEPTANCE: PASS (7/7 checks)
Checked 118 packages in 1.00s
```

## Fix Prompt (if FAIL)

Fix U03 round 2 in M08 only. Everything else passed, so do not change provider endpoints, fields, ranking, fixtures or quote handling, and do not touch tests/acceptance.golden.txt.

File: modules/M08_book_archive_harvesters/src/m08_books_archives/parsing.py, `_deduplicate_tokens` (lines 193-196).

Problem: every operator that follows another operator is dropped, so a valid `AND NOT` or `OR NOT` loses its NOT and an exclusion becomes a requirement. Example: `sociocracy governance AND NOT corporate finance handbook` becomes `sociocracy governance AND corporate finance`.

Fix: when the previous kept token is `AND` or `OR` and the current token is `NOT`, keep the `NOT`. Continue to drop every other adjacent operator, so `OR OR`, `AND OR` and `NOT NOT` still collapse. For example, append the operator when `unique and (unique[-1] not in BOOLEAN_OPERATORS or (token == "NOT" and unique[-1] in {"AND", "OR"}))`. Keep the existing trimming of leading and trailing operators.

Write failing tests first in modules/M08_book_archive_harvesters/tests/test_providers.py:
- `normalize_search_term('sociocracy governance AND NOT corporate finance handbook') == 'sociocracy governance AND NOT corporate'`
- `normalize_search_term('sociocracy AND NOT holacracy AND consent decision') == 'sociocracy AND NOT holacracy'`
- `normalize_search_term('sociocracy governance handbook AND NOT corporate finance') == 'sociocracy governance handbook'` (no dangling operator after the 5-token cut)
- `open_library_request` and `archive_search_request` for the first term both contain `AND NOT corporate` in `q`.
Keep all existing assertions passing unchanged, including `alpha OR alpha OR beta gamma delta` -> `alpha OR beta gamma delta`.

Then run `run.bat gate check M08`, `run.bat gate` and `run.bat verify M08`. Write a new, newest-sorting `modules/M08_book_archive_harvesters/agent-logs/U-<UTC>-U03-r2.md` with all 7 required headings and the fresh Source Tree Hash. Follow M01 rules: no comments or docstrings, at most 300 lines per file (parsing.py is at 283) and 40 lines per function, mypy --strict.

## Non-Coder Test Checklist

Open PowerShell and go to the project folder first:
   cd C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge

TEST 1 - Normal acceptance check (valid input)
1. Paste: .\run.bat verify M08
2. Expect seven [PASS] lines and `M08 ACCEPTANCE: PASS (7/7 checks)`.
3. These checks also cover an Internet Archive outage and a damaged Open Library answer.

TEST 2 - Quality check
1. Paste: .\run.bat gate check M08
2. Expect `GATE: PASS`.

TEST 3 - Search that excludes a word (FAILS today, must pass after the fix)
1. Paste:
   .\.runtime\venv\Scripts\python.exe -c "from m08_books_archives.parsing import normalize_search_term as n; print(n('sociocracy governance AND NOT corporate finance handbook'))"
2. Expect: sociocracy governance AND NOT corporate
3. Today it prints: sociocracy governance AND corporate finance
   The word NOT is missing, so the search asks for the word it should exclude.

TEST 4 - Exact book title (valid input, passes today)
1. Paste:
   .\.runtime\venv\Scripts\python.exe -c "from m08_books_archives.parsing import normalize_search_term as n; q=chr(34); print(n('title:'+q+'Many Voices One Song'+q))"
2. Expect: title:"Many Voices One Song"

TEST 5 - Search with alternatives (valid input, passes today)
1. Paste:
   .\.runtime\venv\Scripts\python.exe -c "from m08_books_archives.parsing import normalize_search_term as n; q=chr(34); print(n('sociocracy OR holacracy OR '+q+'dynamic governance'+q+' OR consent'))"
2. Expect: sociocracy OR holacracy OR "dynamic governance"

TEST 6 - Invalid search text, only punctuation (passes today)
1. Paste:
   .\.runtime\venv\Scripts\python.exe -c "from m08_books_archives.parsing import normalize_search_term as n; print(repr(n('() : ;')))"
2. Expect: '' (empty, so no search is sent).

TEST 7 - All automated tests, including damaged Internet Archive answers
1. Paste: .\.runtime\venv\Scripts\python.exe -m pytest -q modules/M08_book_archive_harvesters/tests
2. Expect every test to pass (46 today, more after the fix) and no failures.
