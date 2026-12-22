# Audit Report — U02 — M10 (Round 2)

- **Timestamp (UTC):** 20261222T152145Z
- **Auditor Engine:** `agy`
- **Effective Verdict:** **FAIL**
- **Auditor Raw `overall_pass`:** `False`

## Audit Gates

- zero_comments_and_lint: PASS — PASS. Full workspace `run.bat gate` run by orchestrator exited 0 (`GATE: PASS (0 problems in 829 files)`). Independent AST + `tokenize` scan of all 9 changed Python files under `modules/M10_dedup_and_acquisition_planner/` (`anchors.py` 247/300 lines max fn 18/40, `function_words.py` 20/300 max fn 0/40, `planner.py` 238/300 max fn 34/40, `prompts.py` 71/300 max fn 19/40, `scoring.py` 272/300 max fn 29/40, `selection.py` 159/300 max fn 24/40, `test_m10_criteria_prompt_and_anchor_wiring.py` 227/300 max fn 23/40, `test_m10_realistic_localized_anchors.py` 179/300 max fn 22/40, `test_m10_symmetric_lexical_anchors.py` 139/300 max fn 14/40) confirmed 0 comments, 0 docstrings, clean `ruff` / `ruff format` / `mypy --strict`, import DAG, lock check, and zero secrets.
- folder_isolation: PASS — PASS. Orchestrator Scope-Lock Precheck is PASS. Verified `git status --short` is clean and `git diff --name-status a1b2f22..HEAD` modifies only files strictly inside `modules/M10_dedup_and_acquisition_planner/` (`agent-logs/U-20261222T133942Z-U02.md`, `agent-logs/U-20261222T143926Z-U02-r1.md`, `src/m10_acquisition_planner/{anchors,function_words,planner,prompts,scoring,selection}.py`, `tests/test_m10_{criteria_prompt_and_anchor_wiring,realistic_localized_anchors,symmetric_lexical_anchors}.py`) plus the exempt audit report `.scratch/rag-forge/audits/sociocracy-v2_U02_M10_r01_agy_FAIL_20261222T142705Z.md`. Zero locked modules (`M01`-`M09`, `M11`-`M18`) were modified and `tests/acceptance.golden.txt` is untouched (SHA-256 `c243f5933441062bf327c4ec940761cccdac10c0c60e9edb5fffd8543a80345a`).
- contract_and_edge_cases: FAIL — FAIL. While `run.bat verify M10` passed (11/11 checks), `pytest modules/M10_dedup_and_acquisition_planner/tests -v` passed (126 passed, 0 skipped), `tests/acceptance.golden.txt` is unchanged (SHA-256 `c243f5933441062bf327c4ec940761cccdac10c0c60e9edb5fffd8543a80345a`), `prompts.py` blank-criteria stripping, `planner.py` non-English `prompt_language` wiring, and 2-3 char non-Latin single-term anchors are fixed, live adversarial probes exposed 3 concrete defects in `anchors.py`:
1. Core-language strictness regression (`anchors.py:176-195` + `planner.py:143`): Because `planner.py:143` now passes `include_prompt_language=True`, English `query_sets` always run through `_localized_anchors()`. `_shares_core_language()` requires >=2 shared tokens per line, which returns `False` for 1-token cores like `("Sociocracy",)` and realistic 2-token cores like `("Sociocracy", "dynamic governance")`, activating `loose_groups` on English and letting off-topic `"Public administration implementation studies in rural healthcare"` and `"Organizational design empirical evaluation in banking"` pass unpenalized (`0.7`). Furthermore, even when `_shares_core_language()` returns `True` (as on the real Sociocracy `acquisition_plan.json`), `_localized_anchors()` merges `extract_anchors((en_queries,))` into `core` instead of returning `core`, injecting stopword-split phrases like `('public', 'administration')`, `('large', 'bureaucratic', 'organization')`, and `('governmental', 'structure')` so off-topic English titles that FAIL `core` (including actual Sociocracy Rank 75 `"The Urgency of the Implementation of Public Administration Ethical Governance..."`, `"Public Administration Reform in Rural Municipalities"`, and `"Large Bureaucratic Organizations in the 19th Century"`) now PASS `localized["en"]`.
2. Foreign function words leak into strict localized phrases (`anchors.py:81-84, 126-135, 183-184`): `extract_anchors()` uses `_is_significant()` which checks only `ANCHOR_STOPWORDS` and ignores `FOREIGN_FUNCTION_WORDS`. On the builder's own Portuguese query `"como adaptar a sociocracia melhorias estruturais"` (`test_m10_realistic_localized_anchors.py:24` and the real Sociocracy plan), `"como"` forms strict phrase `('como', 'adaptar')`, so off-topic `"Como adaptar receitas de bolo de cenoura"` passes unpenalized (`0.7`).
3. Missing consensus-promotion guard (`anchors.py:183-195`): Round 1 Fix Prompt #2 required promoting consensus tokens only when `core` contains a single-token anchor or no standalone single-term localized phrase exists. `_localized_anchors()` promotes consensus unconditionally when `not _shares_core_language()`; on multi-word-only `("Aquaculture and Farming of Sea Pineapple",)` with `"マボヤ\nマボヤ 養殖\nホヤ 養殖 技術"` (where standalone `('マボヤ',)` already exists), `('養殖',)` ("aquaculture") is promoted and lets off-topic `"ティラピアの養殖技術"` pass unpenalized.

Non-blocking findings (not gate failures): `_split_words()` does not NFC-normalize (NFD vs NFC returns False); unsegmented spaceless CJK queries without punctuation become single tokens; minor smells in `function_words.py` (duplicate `"entre"`, unreachable 3-char `"яка"`), `ScoringTopic` unpacked into 5 args in `scoring.py`, and duplicated `FlatEmbeddingEngine` test helper.
- dual_logs_verified: PASS — PASS. Newest-sorting M10 agent log `modules/M10_dedup_and_acquisition_planner/agent-logs/U-20261222T143926Z-U02-r1.md` sorts strictly after `U-20261222T133942Z-U02.md` and `U-20261222T121017Z-U01.md`, contains all 7 required M01 headings (`Ticket`, `Summary`, `Files Changed`, `Gate Result`, `Acceptance Result`, `Source Tree Hash`, `Open Issues`), passes M01 `check_agent_logs(ROOT, (M10,)) == []` with zero secret patterns, and records exact `Source Tree Hash` `cad23651b95cf4ada6b781ca103011c7a28d7a1cfecfbed5f3e062ab25e2fd65` matching both `rag-forge-gate.exe tree-hash M10` and `compute_tree_hash(ROOT, M10)`. Programmatic validation of `app-runtime-logs/2026-12-22/20261222T150704Z-selftest-a8d8.jsonl` confirmed 50/50 valid JSONL lines, 0 missing required schema keys (`ts_utc`, `run_id`, `process`, `module_id`, `level`, `event`, `payload`), 48 `M10` events present, and 0 secret leaks.

## Orchestrator Scope-Lock Precheck

PASS — Zero locked modules touched, zero forbidden outside logic files, zero secret files staged.

## Automated Repo Checks

### `run.bat gate` -> PASS
```text
GATE: PASS (0 problems in 829 files)
Checked 118 packages in 654ms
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
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-22\20261222T150704Z-selftest-a8d8.jsonl
M10 ACCEPTANCE: PASS (11/11 checks)
Checked 118 packages in 1.52s
```

## Fix Prompt (if FAIL)

Fix the 3 concrete defects in `modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/anchors.py` discovered in U02 Round 2 audit, add regression tests, and refresh the M10 agent log:

1. `modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/anchors.py` (lines 176-195, `_shares_core_language` and `_localized_anchors`):
   - Fix `_shares_core_language(core, lines)` so it recognizes queries in the core language even when `core` has only 1 token (e.g. `("Sociocracy",)`) or 2-3 tokens (e.g. `("Sociocracy", "dynamic governance")`): count a line as matching the core language when `passes_lexical_anchor(line, core)` is `True` OR `len(_content_tokens(line) & core.tokens) >= MIN_MULTI_TOKEN_MATCH` (returning `shared * 2 >= len(lines)`).
   - When `_shares_core_language(core, lines)` is `True`, return `core` directly instead of `_merge_anchor_sets(core, extract_anchors((text,)))`. Do NOT merge core-language query fragments (such as stopword-split `('public', 'administration')`, `('large', 'bureaucratic', 'organization')`, or `('governmental', 'structure')`) into `localized[lang]` and do NOT enable `loose_groups` for core-language queries. This preserves strict `core` matching for English (and any core-language) candidates while keeping non-core localized languages (such as `"pt"` on a `prompt_language="pt"` brief with English `canonical_title`/`core_themes`) anchored on their localized queries.

2. `modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/anchors.py` (lines 81-84, 108-135, 183-195, foreign function words in localized strict phrases):
   - Add an optional `extra_stopwords: frozenset[str] = frozenset()` parameter to `_is_significant()`, `_single_term_anchor()`, `_segment_anchors()`, and `extract_anchors()` (defaulting to empty so English `core` words like `"door"`, `"come"`, `"pour"`, `"bile"` remain untouched).
   - In `_localized_anchors()` (for non-core-language queries), extract localized strict anchors via `extract_anchors((text,), extra_stopwords=FOREIGN_FUNCTION_WORDS)`. This prevents foreign function words like Portuguese `"como"` from forming strict phrases such as `('como', 'adaptar')` on `"como adaptar a sociocracia melhorias estruturais"`.

3. `modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/anchors.py` (lines 183-195, consensus promotion guard):
   - Compute `localized_strict = extract_anchors((text,), extra_stopwords=FOREIGN_FUNCTION_WORDS)` first.
   - Gate `_consensus_tokens(lines)` so single-token consensus phrases are promoted ONLY when `any(len(phrase) == 1 for phrase in core.phrases)` OR `not any(len(phrase) == 1 for phrase in localized_strict.phrases)`. When `core` is multi-word-only (e.g. `"Aquaculture and Farming of Sea Pineapple"`) and `localized_strict` already has a standalone single-term anchor (e.g. `"マボヤ"` in `"マボヤ\nマボヤ 養殖\nホヤ 養殖 技術"`), do NOT promote generic repeated words like `"養殖"` to single-token phrases.

4. Optional low-risk hygiene (non-blocking, if convenient while editing):
   - Normalize input with `unicodedata.normalize("NFC", text)` in `_split_words()` so NFD and NFC diacritics match identically.
   - Remove the duplicate `"entre"` in `modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/function_words.py`.

5. Regression tests in `modules/M10_dedup_and_acquisition_planner/tests/test_m10_realistic_localized_anchors.py`:
   - Add a test with English `prompt_language="en"`, concise core `("Sociocracy",)` and `("Sociocracy", "dynamic governance")`, and realistic English `query_sets` (`"Sociocracy public administration implementation studies"`, `"Consent-based decision making organizational design empirical evaluation"`, `"Handbook of Sociocracy in modern organizations"`, `"how to implement sociocracy in schools"`), asserting `"Many Voices One Song: Shared Power with Sociocracy"` scores `COSINE` while off-topic `"Public administration implementation studies in rural healthcare"` and `"Organizational design empirical evaluation in banking"` score `PENALIZED`.
   - Add a test with `SOCIOCRACY_CORE` and English query `"sociocracy implementation guide for public administration\nadapting sociocracy for large bureaucratic organizations"`, asserting `"Public Administration Reform in Rural Municipalities"` and `"Large Bureaucratic Organizations in the 19th Century"` score `PENALIZED`.
   - Add a test asserting off-topic Portuguese `"Como adaptar receitas de bolo de cenoura"` scores `PENALIZED` against `REALISTIC_QUERIES["pt"]`.
   - Add a test with `SEA_PINEAPPLE_CORE` and `{"ja": "マボヤ\nマボヤ 養殖\nホヤ 養殖 技術"}` asserting `"マボヤの養殖技術"` scores `COSINE` while off-topic `"ティラピアの養殖ガイド"` scores `PENALIZED`.

6. Compliance & Dual Logs:
   - Keep `modules/M10_dedup_and_acquisition_planner/tests/acceptance.golden.txt` completely unchanged.
   - Keep 0 comments/docstrings, <=300 lines/file, <=40 lines/fn, `mypy --strict`, clean `ruff`.
   - Run `run.bat gate check M10` (must exit 0 / `GATE: PASS`), `run.bat verify M10` (must exit 0 / `M10 ACCEPTANCE: PASS`), and `run.bat gate` (must exit 0 / `GATE: PASS`).
   - Write a fresh newest-sorting `modules/M10_dedup_and_acquisition_planner/agent-logs/U-<UTC>-U02-r2.md` with all 7 required headings and the exact fresh hash from `run.bat gate tree-hash M10`.

## Non-Coder Test Checklist

### Non-Coder Verification Checklist (U02 — M10 Symmetric Multilingual Anchors & Criteria Prompt)

Run all commands from the repository root (`C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge`) in PowerShell after the Round 2 fix lands.

1. **M10 Module Quality Gate (0 comments/docstrings, line/function caps, ruff, mypy --strict, hash check):**
   ```powershell
   cmd /c run.bat gate check M10
   ```
   - **Expected:** Exits `0` and prints `GATE: PASS (0 problems in ... files)`.

2. **M10 Acceptance Suite (all 11 golden checks + pytest + redacted runtime log):**
   ```powershell
   cmd /c run.bat verify M10
   ```
   - **Expected:** Exits `0`, prints 11 `[PASS]` lines and `M10 ACCEPTANCE: PASS (11/11 checks)`.

3. **Full Workspace Gate (required for final sign-off):**
   ```powershell
   cmd /c run.bat gate
   ```
   - **Expected:** Exits `0` and prints `GATE: PASS`.

4. **Valid Input Test (Single-word English topic, `prompt_language="pt"` multilingual queries, realistic multi-word `pt`/`nl`/`de`/`fr`/`es`/`pl`/`hi`/`zh`/`ar`/`ru` matching, short CJK anchors, and criteria prompt wiring):**
   ```powershell
   .runtime\venv\Scripts\pytest.exe -c pyproject.toml --rootdir . modules/M10_dedup_and_acquisition_planner/tests/test_m10_symmetric_lexical_anchors.py modules/M10_dedup_and_acquisition_planner/tests/test_m10_realistic_localized_anchors.py modules/M10_dedup_and_acquisition_planner/tests/test_m10_criteria_prompt_and_anchor_wiring.py -v
   ```
   - **Expected:** Exits `0`, all tests `PASSED` (0 failed, 0 skipped).

5. **Invalid / Edge-Case Input Test (strict English core preservation, Portuguese function-word rejection, multi-word-only Japanese consensus guard, non-Latin off-topic penalty, and blank criteria stripping):**
   ```powershell
   .runtime\venv\Scripts\python.exe -c "from m10_acquisition_planner.anchors import build_anchor_index, passes_lexical_anchor; from m10_acquisition_planner.prompts import build_score_request; from m10_acquisition_planner.merging import deduplicate; from m10_acquisition_planner.selftest.builders import candidate; idx_en = build_anchor_index(('Sociocracy', 'dynamic governance'), {'en': 'Sociocracy public administration implementation studies\nConsent-based decision making organizational design empirical evaluation\nHandbook of Sociocracy in modern organizations\nadapting sociocracy for large bureaucratic organizations', 'pt': 'Sociocracia governança dinâmica administração pública\ncomo adaptar a sociocracia melhorias estruturais', 'zh': '社会民主管理 共识决策\n社会民主管理 组织实施'}, 'en'); assert passes_lexical_anchor('Many Voices One Song: Shared Power with Sociocracy', idx_en.anchors_for('en')); assert not passes_lexical_anchor('Public administration implementation studies in rural healthcare', idx_en.anchors_for('en')); assert not passes_lexical_anchor('Large Bureaucratic Organizations in the 19th Century', idx_en.anchors_for('en')); assert passes_lexical_anchor('Sociocracia: um guia prático para organizações', idx_en.anchors_for('pt')); assert not passes_lexical_anchor('Como adaptar receitas de bolo de cenoura', idx_en.anchors_for('pt')); assert not passes_lexical_anchor('红烧肉的家常做法', idx_en.anchors_for('zh')); idx_sp = build_anchor_index(('Aquaculture and Farming of Sea Pineapple',), {'ja': 'マボヤ\nマボヤ 養殖\nホヤ 養殖 技術'}, 'en'); assert passes_lexical_anchor('マボヤの養殖技術', idx_sp.anchors_for('ja')); assert not passes_lexical_anchor('ティラピアの養殖ガイド', idx_sp.anchors_for('ja')); req = build_score_request('Sociocracy', ('consent',), deduplicate((candidate('Sociocracy', 'https://a.org/1'),)), inclusion_criteria=('  ', ''), exclusion_criteria=('',)); assert 'criteria' not in req.user_prompt.casefold(); print('ALL EDGE CASES: PASS')"
   ```
   - **Expected:** Exits `0` and prints `ALL EDGE CASES: PASS`.

6. **Verify M10 Source Tree Hash matches newest agent log and golden file is untouched:**
   ```powershell
   .runtime\venv\Scripts\rag-forge-gate.exe tree-hash M10
   Get-Content (Get-ChildItem modules\M10_dedup_and_acquisition_planner\agent-logs\U-*.md | Sort-Object Name | Select-Object -Last 1)
   git diff -- modules/M10_dedup_and_acquisition_planner/tests/acceptance.golden.txt
   ```
   - **Expected:** The 64-character hex hash printed by `tree-hash M10` matches the `# Source Tree Hash` inside the newest `U-*.md` log file, and `git diff` on `acceptance.golden.txt` prints nothing.
