# Audit Report — U05 — M15,M17 (Round 1)

- **Timestamp (UTC):** 20261223T061739Z
- **Auditor Engine:** `claude`
- **Effective Verdict:** **PASS**
- **Auditor Raw `overall_pass`:** `True`

## Audit Gates

- zero_comments_and_lint: PASS — PASS. My pattern scan of every changed source, config, test, HTML, CSS and JS file found no comments, docstrings, noqa, type-ignore, skip or xfail markers; the only hit was the CSS id selector `#handoff-panel`. All changed files are under 300 lines (largest: test_m15_build_health.py at 297, contracts.py at 295). The orchestrator's full `run.bat gate` reported PASS (0 problems in 870 files). My own `gate check M15` also printed PASS (0 problems in 870 files). My `gate check M17` was stopped at the 10-minute background limit before printing a result, so for M17 I rely on the orchestrator's full gate.
- folder_isolation: PASS — PASS. The update is commit 409d915 and the working tree is clean. All 22 changed files are inside modules/M15_pipeline_orchestrator/, modules/M17_local_web_ui/ or config/runtime_config.example.yaml. No locked module was touched and the orchestrator Scope-Lock Precheck is PASS.
- contract_and_edge_cases: PASS — PASS. M15: default_selected_languages is in BuildSettings, the example YAML and BuildDefaults (deduplicated and filtered to search_languages). ProviderDiagnostic and the two new BuildSummary fields are backward compatible and populated from the harvest batch and plan. WarningRaised is emitted for embedding_only, hybrid_partial, error, timeout and rate_limited, with provider messages redacted. M17: only the defaults are pre-checked, with a first-6 fallback; the four presets, the >10 warning, the health banner, status pills and reason_code rows are implemented. I ran the new and changed test files: M15 11 passed, M17 9 passed, none skipped (the Node DOM tests really ran). They cover healthy, degraded, zero-plan, resume, secret-redaction and 10/11-language boundary cases, and assert staging peak <= 1 and 0 at end. acceptance.golden.txt is unchanged in both modules. The edit to test_fallback_language_warning.py is justified: a single-language fallback build now correctly raises the embedding_only warning, and the test still asserts there is no language warning. Non-blocking notes: (1) after a Review-Plan confirm or a resume, the final summary keeps ranking_mode but has empty provider_diagnostics, because no harvest runs in that step; the paused summary does show them. (2) Importing the existing pypdfium2 dependency prints a 'Windows fatal exception: access violation' trace under pytest, but the runs still exit normally and pass.
- dual_logs_verified: PASS — PASS. Both modules have agent-logs/U-20261223T044200Z-U05.md, the newest-sorting entry, with all 7 required headings. The recorded hashes equal the current `gate tree-hash` output: M15 72ccbf85399a8a606dc452d4699c7b4a59a52b4d09828bba77c9e709cae48397 and M17 97ba2aa6f4f24a7ae83573ca38dd70f873066ac71d8d3221a3610349c8064892. The runtime logs 20261223T053923Z-selftest-88d8.jsonl (511 records, 256 from M15) and 20261223T055501Z-selftest-dca8.jsonl (398 records, 69 from M17) parse as valid JSONL with the 8 standard keys and contain no sk- style keys.

## Orchestrator Scope-Lock Precheck

PASS — Zero locked modules touched, zero forbidden outside logic files, zero secret files staged.

## Automated Repo Checks

### `run.bat gate` -> PASS
```text
GATE: PASS (0 problems in 870 files)
Checked 118 packages in 1.39s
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
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-23\20261223T053923Z-selftest-88d8.jsonl
M15 ACCEPTANCE: PASS (19/19 checks)
Checked 118 packages in 1.43s
```

### `run.bat verify M17` -> PASS
```text
[PASS] The web page opens only from this computer, not from the network
[PASS] A demo build started from the web page showed progress for 6 sources and ended "completed"
[PASS] Review-Plan: the plan was shown, 2 sources were unticked, and only 4 were downloaded
[PASS] The Cancel button stopped a running demo build, which ended "cancelled"
[PASS] A second build started while one is running is refused with "A build is already running"
[PASS] In the sign-in demo, the web page showed the operator prompt, and clicking Done continued the build
[PASS] A search for "hybrid search" returned at least 1 result with title and page
[PASS] A request coming from another website was refused
[PASS] The setup form saved the key and never sent it back
[PASS] All automated tests of this module passed
[PASS] The run log has entries from this module and does not contain the test key
[PASS] The judge's own folder watcher saw at most 1 raw file, and 0 at the end
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-23\20261223T055501Z-selftest-dca8.jsonl
M17 ACCEPTANCE: PASS (12/12 checks)
Checked 118 packages in 1.27s
```

## Fix Prompt (if FAIL)

None (audit passed).

## Non-Coder Test Checklist

Open PowerShell and paste:
cd C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge

A. AUTOMATIC CHECKS (each can take several minutes, sometimes more than 10)
1. Paste: .\run.bat gate
   Expected: a line starting "GATE: PASS (0 problems".
2. Paste: .\run.bat gate check M17
   Expected: a line starting "GATE: PASS". (The auditor's own run of this one was stopped by a time limit, so it is worth running.)
3. Paste: .\run.bat verify M15
   Expected: "M15 ACCEPTANCE: PASS (19/19 checks)".
4. Paste: .\run.bat verify M17
   Expected: "M17 ACCEPTANCE: PASS (12/12 checks)".

B. VALID TEST (web page)
1. Start the RAG Forge web page the way you normally do and open the Build page.
2. Look at Search Languages. With the default settings, only 6 boxes are ticked: en, pt, es, fr, de, nl. No language warning is shown.
3. Click "Core 6": 6 boxes are ticked, no warning.
4. Click "Western/Academic": 8 boxes are ticked, no warning.
5. Click "Core 6" again, type a topic and click Build. When the build ends, a "Build Health" box shows the ranking mode and a candidate count for each provider.

C. INVALID / EDGE-CASE TEST (web page)
1. Click "Global 12": 12 boxes are ticked and a warning about more than 10 languages appears.
2. Click "All 33": all 33 boxes are ticked and the warning stays.
3. Untick boxes until 10 remain: the warning disappears. Tick one more (11): it comes back.
4. Run a build while the AI (LLM) service is switched off or unreachable. If sources are found, the Build Health box turns red and shows "Ranking mode: embedding_only" with a DEGRADED label, plus a warning message.
5. Any provider that failed shows a label such as "error", "timeout" or "rate_limited" next to its name.
6. Any rejected or failed source in the list shows its reason code in brackets, for example (REJECTED_OFF_TOPIC).

D. EDGE CASES WITHOUT A REAL BUILD (about 1 to 2 minutes each)
1. Paste: .\.runtime\venv\Scripts\python.exe -m pytest -q modules\M15_pipeline_orchestrator\tests\test_m15_build_defaults.py modules\M15_pipeline_orchestrator\tests\test_m15_build_health.py modules\M15_pipeline_orchestrator\tests\test_m15_build_health_edges.py modules\M15_pipeline_orchestrator\tests\test_fallback_language_warning.py
   Expected last line: "11 passed".
2. Paste: .\.runtime\venv\Scripts\python.exe -m pytest -q modules\M17_local_web_ui\tests\test_m17_build_health_api.py modules\M17_local_web_ui\tests\test_m17_ui_behavior.py
   Expected last line: "9 passed" (Node.js must be installed, otherwise some tests are skipped).
   A "Windows fatal exception: access violation" trace may be printed near the top. Judge the result by the last line.

E. LOG CHECK
1. Paste: .\run.bat gate tree-hash M15
   Expected: 72ccbf85399a8a606dc452d4699c7b4a59a52b4d09828bba77c9e709cae48397
2. Paste: .\run.bat gate tree-hash M17
   Expected: 97ba2aa6f4f24a7ae83573ca38dd70f873066ac71d8d3221a3610349c8064892
3. Open agent-logs\U-20261223T044200Z-U05.md in each module folder. The value under "Source Tree Hash" must be the same as the printed one.
