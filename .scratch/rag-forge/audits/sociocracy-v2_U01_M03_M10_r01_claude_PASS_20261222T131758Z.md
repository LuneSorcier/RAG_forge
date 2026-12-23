# Audit Report — U01 — M03,M10 (Round 1)

- **Timestamp (UTC):** 20261222T131758Z
- **Auditor Engine:** `claude`
- **Effective Verdict:** **PASS**
- **Auditor Raw `overall_pass`:** `True`

## Audit Gates

- zero_comments_and_lint: PASS — PASS. A grep for comment lines and docstrings across every changed .py and .yaml file (commit 4189cfd vs HEAD~1) returned no matches. The orchestrator's full `run.bat gate` returned `GATE: PASS (0 problems in 820 files)`, which covers ruff, ruff format, mypy --strict, the 300-line file limit, the 40-line function limit, the import DAG, the lock check and secret scanning. The largest changed source files are within limits: M10 scoring.py 245 lines, selection.py 251, planner.py 183. M03 events.py (new, 123 lines) only imports m02_runtime.api and M03's own modules, so the DAG is respected. Two non-blocking nits: (1) the constants `MAX_TRANSIENT_RETRIES` and `TRANSIENT_BACKOFF_SECONDS` in transport.py:28-29 repeat the literal defaults of `BackoffPolicy` (5 and 2.0) instead of being used as those defaults, so the two could drift apart; (2) `openai_gateway.py` re-exports `MODULE_ID` from events.py through `__all__` to keep `cli.py` imports working. That is acceptable.
- folder_isolation: PASS — PASS. `git diff HEAD~1 HEAD --name-only` filtered against the allowed paths (modules/M03_llm_gateway/, modules/M10_dedup_and_acquisition_planner/, config/runtime_config.example.yaml, uv.lock) left zero files outside them. None of the locked modules M01, M02 or M04–M09 or M11–M18 were touched. uv.lock is unchanged. Both tests/acceptance.golden.txt files (M03 and M10) are unchanged. The working tree is clean. The orchestrator's Scope-Lock Precheck is PASS.
- contract_and_edge_cases: PASS — PASS. Every requirement in the ticket is implemented as real code, with no stubs.

M03:
- `parse_retry_after_header` (transport.py) accepts numeric seconds and HTTP-dates (via parsedate_to_datetime). It caps the value at `policy.max_delay_seconds` (60.0), clamps negative values to 0, and rejects nan/inf and garbage. A rejected header falls back to exponential backoff.
- `compute_retry_delay` gives base 2.0·2^(n-1) = 2, 4, 8, 16, 32, plus jitter up to +25%, capped at 60, with the exponent clamped. Default retries are now 5.
- `BackoffPolicy` lets tests inject `clock`, `sleep_fn` and `random_unit`. `build_gateway` keeps its old signature and adds an optional keyword `backoff_policy`, defaulting to `context.clock`.
- `LlmSettings.min_request_interval_seconds` defaults to 0.0 with ge=0.0, allow_inf_nan=False and a bool rejection validator. Pacing is enforced through `_wait_pacing`.
- New events: `llm_transient_retry`, which logs delay_source and retry_after_honored, and `llm_request_pacing_wait`. Both are secret-redacted; tests assert the secret never appears in any log.
- Cancellation is checked before and after each sleep.
- Tests (test_backoff_and_pacing.py) cover: numeric and HTTP-date headers, caps, a past date, invalid headers, 5 retries with sleeps [2,4,8,16,32], exhaustion after 6 requests raising LlmUnavailable, pacing waits [3.0, 2.0], cancellation during backoff, and settings validation (negative, bool, nan, inf). All use a FakeClock or injected sleep, so nothing sleeps for real.

M10:
- `RankingMode` now includes `hybrid_partial`. `_check_ranking_mode` applies the three-way rule exactly; a test covers valid and invalid combinations for each mode plus a JSON round-trip.
- `LlmBatchScorer.score` keeps verdicts from completed batches when a later batch fails with LlmUnavailable or LlmInvalidOutput, padding the remaining items with None. It returns None (meaning embedding_only) only when zero batches succeeded, and logs `llm_ranking_partial` or `llm_ranking_unavailable`.
- `combine_scores` and `_ranked_for_item` apply the embedding-only score to items with no verdict and 0.5·cos + 0.5·llm to scored items. `rank_sources` applies `fallback_min_semantic_score` to unscored items and `min_semantic_score` to scored ones. The pure embedding-only path behaves exactly as before.
- `_resolve_ranking_mode` falls back correctly to embedding_only when only unscored items survive filtering.
- The SHA-256 cache over the normalized payload stores successful results only; a test confirms a failed batch is retried, not cached. The cache lives per `score_with_llm` call, as the ticket says ('inside score_with_llm()').
- Enrichment now runs after `choose_slots`, and only on primary + reserve items. A test confirms the LLM runs first and the locator is called only for the 3 kept DOIs. Download links are not used anywhere in scoring or selection, so moving enrichment later cannot change rankings.
- `llm_batch_size` defaults to 20 in code and in the example config, and a test checks both.
- Edits to existing tests are justified and do not weaken them. The prompt count changed from 3 to 2 and per-prompt items from 10 to 20 because of the batch-size change. One enrichment test now sets fallback_min_semantic_score=0.0 and compares a set instead of a list because enrichment now happens in rank order, which the ticket explicitly allows.

Automated checks: `run.bat gate`, `verify M03` (7/7) and `verify M10` (11/11) all exited 0. As an extra downstream check, I ran the M15 orchestrator tests myself (the module that uses M03 and M10): 75 passed, exit 0. A 'Windows fatal exception: access violation' message from pypdfium2 appeared while M13 was being imported. It is printed by faulthandler at import time, does not stop the run, and is unrelated to U01.
- dual_logs_verified: PASS — PASS. `modules/M03_llm_gateway/agent-logs/U-20261222T121017Z-U01.md` and `modules/M10_dedup_and_acquisition_planner/agent-logs/U-20261222T121017Z-U01.md` sort newest, because 'U-' comes after the earlier numbered logs '03-…' and '10-…'. Each contains all 7 required headings (Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash, Open Issues). The logged hashes match what `m01_quality_gate.api.compute_module_tree_hash` returns now: M03 = 78145a8f7355de7dea20efb3470908986c7847747eff349a33104e8fca70df00, M10 = 371d03cfcff48a5aacab034ec8839a3e4e93d533c2ad922cfab8b65fea92f9f0. Runtime traces from verification: app-runtime-logs/2026-12-22/20261222T124744Z-selftest-0c2d.jsonl (36 lines) and 20261222T124927Z-selftest-325b.jsonl (50 lines). Every line parses as JSON, and a secret-pattern scan found 0 matches. The new events (`llm_transient_retry`, `llm_request_pacing_wait`, `llm_ranking_partial`, `llm_ranking_batch_cache_hit`) do not appear in these selftest traces. They are produced in the pytest temporary runtime logs, where the tests check their contents and confirm the secret is redacted.

## Orchestrator Scope-Lock Precheck

PASS — Zero locked modules touched, zero forbidden outside logic files, zero secret files staged.

## Automated Repo Checks

### `run.bat gate` -> PASS
```text
GATE: PASS (0 problems in 820 files)
Checked 118 packages in 805ms
```

### `run.bat verify M03` -> PASS
```text
[PASS] A valid answer comes back as typed data in 1 attempt
[PASS] An invalid answer is retried and accepted on attempt 2
[PASS] Three invalid answers stop with "AI service returned invalid output after 3 attempts"
[PASS] An unreachable AI service is given up within 5 seconds with "AI service not reachable"
[PASS] The API key appears in no log line and no error message
[PASS] All automated tests of this module passed
[PASS] The run log has entries from this module and does not contain the test key
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-22\20261222T124744Z-selftest-0c2d.jsonl
M03 ACCEPTANCE: PASS (7/7 checks)
Checked 118 packages in 2.01s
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
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-22\20261222T124927Z-selftest-325b.jsonl
M10 ACCEPTANCE: PASS (11/11 checks)
Checked 118 packages in 965ms
```

## Fix Prompt (if FAIL)

None (audit passed).

## Non-Coder Test Checklist

Open a Command Prompt in the RAG_forge folder (C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge) and run each step in order.

1. Quality gate (valid test)
   Paste: run.bat gate check M03
   Expect: a line saying GATE: PASS
   Paste: run.bat gate check M10
   Expect: a line saying GATE: PASS

2. Acceptance checks (valid test)
   Paste: run.bat verify M03
   Expect: the last summary line says M03 ACCEPTANCE: PASS (7/7 checks)
   Paste: run.bat verify M10
   Expect: the last summary line says M10 ACCEPTANCE: PASS (11/11 checks)

3. Rate-limit handling: the AI service says 'busy' (HTTP 429/503) and the app waits before retrying (edge-case test)
   Paste: .runtime\venv\Scripts\python.exe -m pytest -q modules\M03_llm_gateway\tests\test_backoff_and_pacing.py
   Expect: 9 passed, finishing in a few seconds with no real waiting. These tests prove:
   - the app obeys the service's 'Retry-After' instruction, never waiting more than 60 seconds;
   - when there is no instruction, it waits 2, 4, 8, 16 and 32 seconds;
   - it gives up after 5 retries;
   - the optional spacing between requests works;
   - the API key never appears in the logs.

4. Partial AI scores are kept when the AI fails mid-way (edge-case test)
   Paste: .runtime\venv\Scripts\python.exe -m pytest -q modules\M10_dedup_and_acquisition_planner\tests\test_m10_partial_verdicts.py modules\M10_dedup_and_acquisition_planner\tests\test_m10_ranking_mode_contracts.py
   Expect: all tests pass. These tests prove:
   - a plan where the AI scored only some sources is labelled 'hybrid_partial' and keeps the scores the AI did give;
   - if the AI fails on the very first batch, the plan is labelled 'embedding_only';
   - an invalid plan, such as one labelled 'hybrid_partial' with no AI-scored sources, is rejected.

5. Open-access lookup now runs only on sources that made it into the plan, plus the batch cache (valid and edge-case test)
   Paste: .runtime\venv\Scripts\python.exe -m pytest -q modules\M10_dedup_and_acquisition_planner\tests\test_m10_post_rank_enrichment_and_cache.py
   Expect: 5 passed. The lookup is called only for the 3 kept sources, never for the 2 dropped ones. A repeated identical batch is answered from the cache, and a failed batch is retried rather than cached.

6. Config default (valid test)
   Paste: findstr /C:"llm_batch_size" config\runtime_config.example.yaml
   Expect: llm_batch_size: 20

7. Invalid setting is rejected (invalid-input test)
   Paste: .runtime\venv\Scripts\python.exe -c "from m03_llm_gateway.contracts import LlmSettings; LlmSettings(min_request_interval_seconds=-1)"
   Expect: an error ending in ValidationError that mentions 'greater than or equal to 0'. This error is the correct result.

8. Agent logs are fresh (valid test)
   Paste: .runtime\venv\Scripts\python.exe -c "from pathlib import Path; from m01_quality_gate.api import compute_module_tree_hash as h; r=Path('.').resolve(); print(h(r,'M03')); print(h(r,'M10'))"
   Expect:
   - the first line matches the 'Source Tree Hash' in modules\M03_llm_gateway\agent-logs\U-20261222T121017Z-U01.md (78145a8f…df00);
   - the second line matches the one in modules\M10_dedup_and_acquisition_planner\agent-logs\U-20261222T121017Z-U01.md (371d03cf…f9f0).

9. Golden files untouched (valid test)
   Paste: git diff HEAD~1 HEAD --stat -- modules/M03_llm_gateway/tests/acceptance.golden.txt modules/M10_dedup_and_acquisition_planner/tests/acceptance.golden.txt
   Expect: no output at all.
