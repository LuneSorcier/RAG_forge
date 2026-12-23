# Audit Report — U03 — M08 (Round 1)

- **Timestamp (UTC):** 20261222T170826Z
- **Auditor Engine:** `claude`
- **Effective Verdict:** **FAIL**
- **Auditor Raw `overall_pass`:** `False`

## Audit Gates

- zero_comments_and_lint: PASS — PASS. A search of the added Python lines found no comments or docstrings. The orchestrator's full `run.bat gate` reported `GATE: PASS (0 problems in 834 files)`; I did not re-run it. The largest M08 file is tests/test_u03_ranked_book_search.py at 291 lines, under the 300 limit.
- folder_isolation: PASS — PASS. `git diff HEAD~1 --name-only` lists only paths under modules/M08_book_archive_harvesters/. No locked module, uv.lock, pyproject.toml or acceptance.golden.txt was changed. The orchestrator Scope-Lock Precheck is PASS, and the working tree was clean after my checks.
- contract_and_edge_cases: FAIL — FAIL. The main ticket items are implemented: `ia`, `edition_count` and `ratings_average` are requested; edition_count ranking is stable and descending; Internet Archive uses /advancedsearch.php with strict response.docs validation. All 42 M08 tests passed when I ran them, golden is untouched, and the re-keyed Internet Archive fixture has the same 8 items as before. Live requests confirmed that archive.org accepts the comma-joined `fl[]` and `sort[]=downloads desc`, and that Open Library accepts the new field names. The failure is in the new query normalization, which corrupts well-formed queries that were previously sent intact.

1) Unbalanced quotes (src/m08_books_archives/parsing.py:20 QUERY_EDGE_PUNCTUATION and normalize_search_term). Double quotes are stripped from each whitespace token separately, so `title:"Many Voices One Song"` becomes `title:"Many Voices One Song` with no closing quote. This happens even for terms of 5 tokens or fewer, which are not overly long. Live result on Open Library: the original form returns 8 hits and the normalized form returns 0. On archive.org, a request with the same unbalanced phrase returns `{"error":"a structure was opened but not closed"}`, which has no `response` object, so the provider would raise ProviderResponseInvalid. The ticket's reference report (line 237) recommends exactly this `title:"Many Voices One Song"` form. The current M05 prompt does not ask for fielded queries, so the default path is unlikely to hit this today, but book_queries is free text and nothing rejects such terms.

2) Boolean operators deduplicated (parsing.py `_deduplicate_tokens`, called by `_compact_query_tokens`). `sociocracy OR holacracy OR "dynamic governance" OR consent` becomes `sociocracy OR holacracy dynamic governance`. The second OR is dropped, which turns alternatives into required words and reduces recall, the problem this ticket is meant to fix.

No test covers either case.
- dual_logs_verified: PASS — PASS. agent-logs/U-20261222T162833Z-U03.md is the newest-sorting M08 log and has all 7 required headings. Its Source Tree Hash 7a8604b2a5bfff107705a963888e0343c2936ff1aea95d5979bcf997e6cb9204 equals the value I recomputed with compute_module_tree_hash. The selftest trace app-runtime-logs/2026-12-22/20261222T170215Z-selftest-ccfa.jsonl parses as 67 valid JSON lines, includes M08 events, and a secret-pattern search found nothing; the acceptance check for the test key also passed. Minor, non-blocking: the log's Files Changed list omits the two removed fixtures (internet_archive/7cb9bbfe59ec7225.json and open_library/ec6f8f53faebd66c.json).

## Orchestrator Scope-Lock Precheck

PASS — Zero locked modules touched, zero forbidden outside logic files, zero secret files staged.

## Automated Repo Checks

### `run.bat gate` -> PASS
```text
GATE: PASS (0 problems in 834 files)
Checked 118 packages in 1.19s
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
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-22\20261222T170215Z-selftest-ccfa.jsonl
M08 ACCEPTANCE: PASS (7/7 checks)
Checked 118 packages in 967ms
```

## Fix Prompt (if FAIL)

Fix U03 round 1 in M08 only. Everything else in U03 passed, so do not change the providers' endpoints, fields, ranking or fixtures, and do not touch tests/acceptance.golden.txt.

File: modules/M08_book_archive_harvesters/src/m08_books_archives/parsing.py

1. `normalize_search_term` (with `QUERY_EDGE_PUNCTUATION`, line 20) strips `"` from each whitespace token, so `title:"Many Voices One Song"` becomes `title:"Many Voices One Song` (unbalanced). Live Open Library then returns 0 hits instead of 8, and archive.org returns a syntax error for an unbalanced phrase.
   - Tokenize so that a balanced quoted phrase, with an optional field prefix, is one indivisible token, for example with the pattern `[^\s"]*"[^"]*"|[^\s"]+`.
   - Do not strip `"` from the edges of a balanced phrase token. Keep stripping the other edge punctuation from ordinary tokens.
   - Drop any unmatched `"` and any empty phrase.
   - Make sure `_truncate_query_length` can never return a string with an odd number of `"`.

2. `_deduplicate_tokens` / `_compact_query_tokens` remove repeated boolean operators, so `sociocracy OR holacracy OR "dynamic governance" OR consent` loses its second OR.
   - Exempt BOOLEAN_OPERATORS from deduplication.
   - Collapse adjacent operators left behind when a duplicate word is removed, so the output never contains `OR OR`.
   - Keep the existing trimming of leading and trailing operators.

Write failing tests first in modules/M08_book_archive_harvesters/tests/test_providers.py (test_u03_ranked_book_search.py is already 291 lines and the limit is 300):
- `normalize_search_term('title:"Many Voices One Song"') == 'title:"Many Voices One Song"'`
- `open_library_request('title:"Many Voices One Song"', 'en', 5)` gives q `(title:"Many Voices One Song") language:eng`, and `archive_search_request` also keeps the phrase intact.
- A term with one unmatched quote, such as `title:"Many Voices`, produces output with no `"`.
- A quoted phrase longer than 120 characters produces output with an even number of `"`.
- `normalize_search_term('sociocracy OR holacracy OR "dynamic governance" OR consent') == 'sociocracy OR holacracy OR "dynamic governance"'`
- `normalize_search_term('alpha OR alpha OR beta gamma delta')` contains no `OR OR`.
Keep all existing assertions passing unchanged.

Then run `run.bat gate check M08`, `run.bat gate` and `run.bat verify M08`. Write a new, newest-sorting `modules/M08_book_archive_harvesters/agent-logs/U-<UTC>-U03.md` with all 7 required headings and the fresh Source Tree Hash. Also list the removed fixtures internet_archive/7cb9bbfe59ec7225.json and open_library/ec6f8f53faebd66c.json under Files Changed. Follow M01 rules: no comments or docstrings, at most 300 lines per file and 40 lines per function, mypy --strict.

## Non-Coder Test Checklist

Open PowerShell and go to the project folder first:
   cd C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge

TEST 1 - Normal acceptance check (valid input)
1. Paste: .\run.bat verify M08
2. Expect seven [PASS] lines and the last result `M08 ACCEPTANCE: PASS (7/7 checks)`.
3. These lines also cover bad situations: an Internet Archive outage and a damaged Open Library answer.

TEST 2 - Quality check
1. Paste: .\run.bat gate check M08
2. Expect `GATE: PASS`.

TEST 3 - Valid search text with an exact book title (FAILS today, must pass after the fix)
1. Paste these two lines:
   $q = [string][char]34
   uv run --no-sync python -c "from m08_books_archives.parsing import normalize_search_term as n; q=chr(34); print(n('title:'+q+'Many Voices One Song'+q))"
2. Expect: title:"Many Voices One Song"
3. Today the closing quote mark is missing. That is the bug.

TEST 4 - Search text with alternatives (FAILS today, must pass after the fix)
1. Paste:
   uv run --no-sync python -c "from m08_books_archives.parsing import normalize_search_term as n; q=chr(34); print(n('sociocracy OR holacracy OR '+q+'dynamic governance'+q+' OR consent'))"
2. Expect: sociocracy OR holacracy OR "dynamic governance"
3. Today the second OR is missing.

TEST 5 - Invalid search text (only punctuation)
1. Paste:
   uv run --no-sync python -c "from m08_books_archives.parsing import normalize_search_term as n; print(repr(n('() : ;')))"
2. Expect: '' (empty, so no search is sent).

TEST 6 - Automated tests, including damaged Internet Archive answers
1. Paste: uv run --no-sync pytest -q modules/M08_book_archive_harvesters/tests
2. Expect every test to pass (42 today, more after the fix) and no failures.

TEST 7 - Live view of the new Internet Archive search (optional, needs internet)
1. Open this address in a browser:
   https://archive.org/advancedsearch.php?q=(sociocracy)+AND+mediatype:texts&fl[]=identifier,title&sort[]=downloads+desc&rows=5&output=json
2. Expect a text answer containing "response" and "docs".
