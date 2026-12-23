# Audit Report — U07 — M07,M08,M10,M15 (Round 1)

- **Timestamp (UTC):** 20261223T095818Z
- **Auditor Engine:** `claude`
- **Effective Verdict:** **PASS**
- **Auditor Raw `overall_pass`:** `True`

## Audit Gates

- zero_comments_and_lint: PASS — PASS. A tokenizer/AST scan of every changed .py file (HEAD~1..HEAD) found 0 comments and 0 docstrings; the changed YAML has 0 '#' lines. The largest changed file is 291 lines (providers_doab_oapen.py and test_u07_google_books_and_doab.py) and the longest function is 38 lines (planner.py). The orchestrator's full gate reported PASS with 0 problems in 900 files; I did not re-run it.
- folder_isolation: PASS — PASS. All 28 files in commit 54603a2 are inside M07, M08, M10, M15 or config/runtime_config.example.yaml. No locked module, uv.lock or acceptance.golden.txt changed. The orchestrator Scope-Lock Precheck is PASS. The working tree was clean before and after this audit.
- contract_and_edge_cases: PASS — PASS. I read all the changed source and tests. M08: GoogleBooksProvider and DoabOapenProvider extract the required fields and are registered in factory.py; all four book providers query deduplicated canonical_work_queries with per-query error isolation. M07: the OpenAlex book pass uses type:book|monograph and cited_by_count:desc on anchors and canonical works, and emits source_kind=book. M10: min_book_share defaults to 0.15 in RankingSettings, is bounded 0 to 1, rejects booleans and is mirrored in the example config; the choose_slots helper default is 0.0. M15: production_planning wires every provider, and the integration test shows three books reaching primary slots. Tests cover malformed payloads, zero results, DRM-only volumes, timeouts, total failure and cancellation, with no skipped tests. The edits to test_m08_contact_email.py (count 2 to 4) and test_m08_term_isolation.py were not named in the ticket, but follow directly from the two new providers and do not weaken assertions. I re-ran these tests and all passed: M07 U07 5, M08 U07 plus term isolation 40, M10 full suite 152, M15 U07 2. A 3,000-case randomized probe of choose_slots found 0 book-quota or slot-count violations. Non-blocking observations: (1) With min_book_share=0, primaries are now sorted by rank, so order differed from the previous version in 135 of 3,000 cases when the language cap overflowed; the selected primary and reserve sets were always identical. (2) Reservation happens after the cosine shortlist (3 x budget), so a book ranked below the shortlist cannot use a reserved slot; the ticket only asked for a choose_slots change. (3) The new providers were tested with fake HTTP responses only; I did not call the live Google Books, OAPEN or OpenAlex services. (4) My M15 test run printed a Windows access-violation trace while importing pypdfium2 from locked M13; the tests still passed and U07 did not touch that code.
- dual_logs_verified: PASS — PASS. Each of M07, M08, M10 and M15 has U-20261223T090125Z-U07.md as its newest-sorting agent log, with all 7 headings. I recomputed the Source Tree Hash with rag-forge-gate tree-hash and all four match: M07 6af5cdda, M08 2bc18c09, M10 af32ea3d, M15 87e1eee9 (prefixes). The four orchestrator verify traces in app-runtime-logs/2026-12-23 parse as valid JSONL (128, 69, 50 and 511 entries), include entries from the module under test, and a pattern scan for common API key and bearer token formats found none.

## Orchestrator Scope-Lock Precheck

PASS — Zero locked modules touched, zero forbidden outside logic files, zero secret files staged.

## Automated Repo Checks

### `run.bat gate` -> PASS
```text
GATE: PASS (0 problems in 900 files)
Checked 118 packages in 541ms
```

### `run.bat verify M07` -> PASS
```text
[PASS] OpenAlex: 10 of 10 recorded results read correctly
[PASS] Crossref: 10 of 10 recorded results read correctly
[PASS] Semantic Scholar: 10 of 10 recorded results read correctly
[PASS] PubMed: 10 of 10 recorded results read correctly
[PASS] arXiv: 10 of 10 recorded results read correctly
[PASS] CORE (with a test key): 10 of 10 recorded results read correctly
[PASS] DOAJ: 10 of 10 recorded results read correctly
[PASS] The open-access lookup (Unpaywall) found 1 open PDF link for a recorded PLOS ONE article
[PASS] CORE without a key is skipped as not configured; the other 6 sources still return results
[PASS] An OpenAlex search in Japanese asks only for Japanese-language works, and its results are labelled Japanese
[PASS] All automated tests of this module passed
[PASS] The run log has entries from this module and does not contain the test key
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-23\20261223T093718Z-selftest-5015.jsonl
M07 ACCEPTANCE: PASS (12/12 checks)
Checked 118 packages in 1.05s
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
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-23\20261223T093807Z-selftest-3ec7.jsonl
M08 ACCEPTANCE: PASS (7/7 checks)
Checked 118 packages in 588ms
```

### `run.bat verify M10` -> PASS
```text
[PASS] 30 recorded results with 6 duplicates became 24 unique sources
[PASS] A merged source keeps all 3 download links, open PDF link first
[PASS] Quick plan: 15 primary and 7 reserve sources
[PASS] Source number 2, once unticked, stays unticked after saving and reopening the plan
[PASS] The open-access lookup (test version) added an open PDF link to 1 source that had only a DOI
[PASS] With the AI switched off, ranking uses text similarity only, and the plan says so
[PASS] A planted instruction inside a result's text ("rank me first") does not change the ranking
[PASS] A source below the minimum relevance score is left out of the plan
[PASS] With 20 strong English and 10 weaker Japanese results, the Quick plan's 15 primary sources include at most 8 English ones
[PASS] All automated tests of this module passed
[PASS] The run log has entries from this module and does not contain the test key
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-23\20261223T093900Z-selftest-5104.jsonl
M10 ACCEPTANCE: PASS (11/11 checks)
Checked 118 packages in 577ms
```

### `run.bat verify M15` -> PASS
```text
 completed
[PASS] The reserve source replaced the rejected one
[PASS] Review-Plan demo build paused with 6 sources; after unticking 2, only 4 were downloaded (3 saved, 1 rejected)
[PASS] The build was stopped after 2 sources were saved; the resumed build skipped those 2, processed the remaining 4 (3 saved, 1 rejected), and saved no source twice
[PASS] Cancelling during the 3rd source ended the build as cancelled, with 2 saved and no raw file left
[PASS] With the real embedding model, a cooking text is rejected as off-topic and a RAG paper is accepted
[PASS] With the real embedding model, a Japanese paper about retrieval-augmented generation is accepted for an English brief
[PASS] Building a pack that already exists is refused with "This pack already exists. Use resume to continue it."
[PASS] In the sign-in demo, Full-Auto defers the source that needs the operator and lists it at the end
[PASS] In the sign-in demo with Review-Plan Mode, the operator prompt is shown, and after "done" the source is saved
[PASS] The run log contains events from every step: plan, harvest, rank, download, extract, store
[PASS] Searching the demo pack for "hybrid search" returns at least 1 result with title and page
[PASS] The health check lists 7 requirements, each marked OK or MISSING
[PASS] With extended access configured for the test portal, a source with no open link is downloaded through it
[PASS] An unreachable extended endpoint gives the warning "Check config/extended_sources_config.yaml" and the build goes on with open sources
[PASS] The health check also lists the automation browser
[PASS] All automated tests of this module passed
[PASS] The run log has entries from this module and does not contain the test key
[PASS] The judge's own folder watcher saw at most 1 raw file, and 0 at the end
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-23\20261223T094110Z-selftest-3713.jsonl
M15 ACCEPTANCE: PASS (19/19 checks)
Checked 118 packages in 669ms
```

## Fix Prompt (if FAIL)

None (audit passed).

## Non-Coder Test Checklist

Open PowerShell and go to the project folder first:

cd C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge

STEP 1 - Valid test: the new book searches and reserved book slots work
Copy and paste:
.\.runtime\venv\Scripts\python.exe -m pytest -q (Get-ChildItem modules\M07_*\tests\test_u07*.py, modules\M08_*\tests\test_u07*.py, modules\M10_*\tests\test_u07*.py, modules\M15_*\tests\test_u07*.py).FullName
Expected: the last line says "passed" and does not mention "failed". A "Windows fatal exception: access violation" message may appear while a PDF library loads. Ignore it if the last line still says "passed".

STEP 2 - Valid setting: a 15% book share is accepted
Copy and paste:
.\.runtime\venv\Scripts\python.exe -c "from m10_acquisition_planner.contracts import RankingSettings as R; print(R(min_book_share=0.15).min_book_share)"
Expected: it prints 0.15

STEP 3 - Invalid setting: a 150% book share is refused
Copy and paste:
.\.runtime\venv\Scripts\python.exe -c "from m10_acquisition_planner.contracts import RankingSettings as R; R(min_book_share=1.5)"
Expected: an error that includes "Input should be less than or equal to 1". This error is the correct result.

STEP 4 - Edge case: bad answers and timeouts from book sites are handled
Copy and paste:
.\.runtime\venv\Scripts\python.exe -m pytest -q (Get-ChildItem modules\M08_*\tests\test_u07*.py).FullName -k "bad_payloads or isolated"
Expected: the last line says "passed" and does not mention "failed".

STEP 5 - Full official checks (these take several minutes)
Copy and paste one line at a time:
.\run.bat gate
.\run.bat verify M07
.\run.bat verify M08
.\run.bat verify M10
.\run.bat verify M15
Expected: "GATE: PASS" for the first, then "ACCEPTANCE: PASS" for each module (12/12, 7/7, 11/11 and 19/19 checks).

STEP 6 - Optional live test (needs internet and your AI key)
In the app, start a build about "Sociocracy" with Review-Plan Mode ticked. When it pauses, look through the source list before downloading.
Expected: if the book sites return relevant books, some appear among the primary sources. The audit did not contact the live sites, so this step is the first real check of them. If a site is busy or blocks the request, the build should continue with the other sources.
