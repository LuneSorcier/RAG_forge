# Audit Report — U02 — M10 (Round 1)

- **Timestamp (UTC):** 20261222T142705Z
- **Auditor Engine:** `agy`
- **Effective Verdict:** **FAIL**
- **Auditor Raw `overall_pass`:** `False`

## Audit Gates

- zero_comments_and_lint: FAIL — FAIL. M10's own changed files are clean: `run.bat gate check M10` exited 0 (`GATE: PASS (0 problems in 825 files)`), and direct AST/M01 scanner inspection confirmed 0 comments/docstrings across all 7 changed code/test files (`anchors.py` 176/300 lines max fn 19/40, `planner.py` 238/300 max fn 34/40, `prompts.py` 69/300 max fn 19/40, `scoring.py` 272/300 max fn 29/40, `selection.py` 159/300 max fn 24/40, `test_m10_criteria_prompt_and_anchor_wiring.py` 177/300 max fn 29/40, `test_m10_symmetric_lexical_anchors.py` 139/300 max fn 14/40), 0 readability/import/secret violations, and valid `uv.lock`. HOWEVER, Gate 1 requires full `run.bat gate` to exit 0, and the orchestrator's pre-audit `run.bat gate` FAILED with exit 124 (`Command timed out after 1800s`). (Independent M15 test probing also revealed an unrelated Windows `pypdfium2` access violation during M13/M15 import under host load.) Because full `run.bat gate` did not exit 0, Gate 1 is FAIL.
- folder_isolation: PASS — PASS. Orchestrator Scope-Lock Precheck is PASS. Verified via `git status --short` (empty/clean) and `git diff a1b2f22..09e9fff --name-only` that commit `09e9fff` modified exactly 8 files, all strictly inside `modules/M10_dedup_and_acquisition_planner/` (`agent-logs/U-20261222T133942Z-U02.md`, `src/m10_acquisition_planner/{anchors,planner,prompts,scoring,selection}.py`, `tests/test_m10_{criteria_prompt_and_anchor_wiring,symmetric_lexical_anchors}.py`). Zero locked modules (`M01`–`M09`, `M11`–`M18`), zero outside logic files, and zero forbidden secret files were modified; `tests/acceptance.golden.txt` is untouched.
- contract_and_edge_cases: FAIL — FAIL. While `run.bat verify M10` passed (11/11 checks), `pytest modules/M10_dedup_and_acquisition_planner/tests -v` passed (95 passed, 0 skipped), `tests/acceptance.golden.txt` is unchanged (SHA-256 `c243f5933441062bf327c4ec940761cccdac10c0c60e9edb5fffd8543a80345a`), and backward-compatible defaults on `combine_scores()`, `build_score_request()`, and `score_with_llm()` are preserved, adversarial probes exposed 4 concrete defects in M10 (plus full `run.bat gate` exiting 124):
1. `planner.py:143` (`_combine_with_anchors`) passes `_localized_query_map(brief)` with default `include_prompt_language=False`, stripping `brief.prompt_language` from `localized_anchor_texts`. Live Probe 1 with `prompt_language="pt"`, English `canonical_title`/`core_themes`, and Portuguese `query_sets` containing `"Sociocracia"` (the exact real Sociocracy brief structure) dropped `"Sociocracia: um guia prático para organizações"` (`language="pt"`) due to the 55% penalty against English-only `core` anchors.
2. `anchors.py:85-122` fails on realistic multi-word `M05` localized query sets (without a synthetic 1-word query line). Tested live against the actual Sociocracy `acquisition_plan.json` (and Probe 5 for multi-word `zh`), on-topic titles in `pt` (`"Sociocracia: um guia prático para organizações"`), `nl` (`"Sociocratie in de praktijk van zorginstellingen"`, `"Sociocratie: De organisatie van de besluitvorming"`), `de` (`"Soziokratie im Unternehmen einführen"`), `es` (`"Sociocracia en la práctica comunitaria"`), and `zh` (`"社会民主管理在企业中的实践"` against `"社会民主管理 共识决策\n社会民主管理 组织实施"`) all returned `False` from `passes_lexical_anchor()` and received the 55% penalty. `test_m10_symmetric_lexical_anchors.py:73` masked this by prepending a synthetic 1-word line `f"{anchor}\n..."`.
3. `anchors.py:85-89` (`_single_term_anchor`) unconditionally requires `len(significant[0]) >= 4` (`MIN_SINGLE_ANCHOR_LENGTH`) even for non-Latin scripts, despite `MIN_NON_LATIN_TOKEN_LENGTH = 2`. Live Probe 2 showed single-word Japanese `"マボヤ"` (3 chars) and Chinese `"海鞘"` (2 chars) anchors are silently dropped when merged with multi-word English core anchors, causing `"マボヤの養殖技術"` and `"海鞘养殖技术"` to fail `passes_lexical_anchor()`.
4. `prompts.py:39-48` (`_criteria_block`) does not strip/filter blank strings; Live Probe 3 with `inclusion_criteria=("  ", "")` and `exclusion_criteria=("",)` emitted malformed `"Inclusion criteria:   ; "` and `"Exclusion criteria: "` lines plus `CRITERIA_GUIDANCE`.
5. Automated full `run.bat gate` exited 124 (not 0).
- dual_logs_verified: PASS — PASS. M10 `agent-logs/` newest-sorting entry is `modules/M10_dedup_and_acquisition_planner/agent-logs/U-20261222T133942Z-U02.md` (sorting after `U-20261222T121017Z-U01.md`). Verified all 7 required M01 headings (`Ticket`, `Summary`, `Files Changed`, `Gate Result`, `Acceptance Result`, `Source Tree Hash`, `Open Issues`), zero secret-pattern matches (`check_agent_logs` returned `[]`), and exact `Source Tree Hash` match (`3edf136ae377e2e21c6028cf40a75e5220ad2388582b6d3a15f3ab888b385ad2` from both `rag-forge-gate.exe tree-hash M10` and `compute_tree_hash`). Programmatically validated all 50 lines of `app-runtime-logs/2026-12-22/20261222T141538Z-selftest-1308.jsonl`: 50/50 valid JSON records, 0 missing required schema keys (`ts_utc`, `run_id`, `process`, `module_id`, `level`, `event`, `payload`), 48 `M10` events present, and dummy test key `***` absent (`has_dummy=False`).

## Orchestrator Scope-Lock Precheck

PASS — Zero locked modules touched, zero forbidden outside logic files, zero secret files staged.

## Automated Repo Checks

### `run.bat gate` -> FAIL (exit 124)
```text
Command timed out after 1800s: Command '['cmd', '/c', 'run.bat', 'gate']' timed out after 1800 seconds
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
RUNTIME LOG: C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge\app-runtime-logs\2026-12-22\20261222T141538Z-selftest-1308.jsonl
M10 ACCEPTANCE: PASS (11/11 checks)
Checked 118 packages in 1.24s
```

## Fix Prompt (if FAIL)

Fix the 4 M10 defects discovered in U02 Round 1 audit, update regression tests, and refresh the M10 agent log:

1. `modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/planner.py` (line 143, `_combine_with_anchors`):
   - Change `localized_anchor_texts=_localized_query_map(brief)` to `localized_anchor_texts=_localized_query_map(brief, include_prompt_language=True)`.
   - Keep `_localized_query_map(brief)` unchanged at line 172 in `shortlist_by_cosine()` so existing `test_build_plan_uses_localized_query_sets_for_non_prompt_languages` (`len(spy.query_batches[0]) == 2`) stays green.
   - Rationale: When `brief.prompt_language` is non-English (e.g. `"pt"`, as in the Sociocracy audit brief) while `canonical_title`/`core_themes` are English, `include_prompt_language=False` omits `"pt"` from `localized_anchor_texts`, causing `anchors_for("pt")` to fall back to English-only `core` and penalize Portuguese candidates by 55%.

2. `modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/anchors.py` (lines 85–145):
   - In `_single_term_anchor()` (lines 85–89): apply `MIN_SINGLE_ANCHOR_LENGTH` (`4`) only when `_is_latin_word(significant[0])` is `True`, and `MIN_NON_LATIN_TOKEN_LENGTH` (`2`) when `False`, so 2–3 character non-Latin single-word anchors (e.g. `"マボヤ"`, `"ホヤ"`, `"海鞘"`) are not silently dropped from `phrases`.
   - In localized anchor extraction (`build_anchor_index()`, lines 131–145): handle realistic multi-word `M05` `LocalizedQuerySet` queries (3–8 words per line, with no standalone 1-word query line). Currently, every multi-word localized query becomes a strict 4–7 word all-tokens-required phrase (including unstripped foreign function words like `voor`, `als`, `van`, `von`, `zur`, `und`, `para`, `dans`, `des`, `los`, `las`), causing on-topic `pt`, `nl`, `de`, `es`, and multi-word `zh` titles to fail `passes_lexical_anchor()` and take the 55% penalty on the real Sociocracy brief.
   - Minimal fix for localized queries: extract localized anchors per language by (a) keeping explicit phrases/single-term anchors from `extract_anchors((text,))`, (b) promoting consensus/top-frequency localized content tokens (excluding common short function words, length >= 4 Latin / >= 2 non-Latin) that appear in >= 2 distinct localized query lines when `core` contains a single-token anchor (or when no standalone single-term localized phrase exists and the language differs from a multi-word-only English core), and (c) for long (> 2-word) localized query runs, allowing a candidate to pass if it matches at least 2 distinct significant tokens from that localized query (instead of requiring every word of a 6-word query). Preserve strict `core` matching so existing off-topic tests (including `"Pineapple Farming in Costa Rica"` and `"Freshwater Tilapia Aquaculture"` against `"Aquaculture and Farming of Sea Pineapple"`, plus off-topic `pt`/`nl`/`de`/`fr`/`es`/`zh`/`ar`/`ru` titles) remain penalized.

3. `modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/prompts.py` (lines 39–48, `_criteria_block`):
   - Strip each item and discard empty/whitespace-only entries (`[item.strip() for item in ... if item.strip()]`) before building `Inclusion criteria:` / `Exclusion criteria:` lines, so blank-only sequences return `""` instead of emitting empty criteria lines and `CRITERIA_GUIDANCE`.

4. Regression tests in `modules/M10_dedup_and_acquisition_planner/tests/`:
   - Add a test in `test_m10_criteria_prompt_and_anchor_wiring.py` with `prompt_language="pt"`, English `canonical_title`/`core_themes` (`"Sociocracy"`, `"dynamic governance"`), and Portuguese `query_sets` verifying `"Sociocracia: um guia prático para organizações"` (`language="pt"`) is kept unpenalized and `"Receitas tradicionais de bolo de cenoura"` (`language="pt"`) is dropped/penalized.
   - Add tests in `test_m10_symmetric_lexical_anchors.py` using realistic multi-word localized query sets (NO prepended synthetic 1-word line) for `pt`, `nl`, `de`, `fr`, `es` and non-Latin `zh`, `ar`, `ru`, asserting on-topic titles score `COSINE` (unpenalized) and off-topic titles score `PENALIZED`.
   - Add a test for 2–3 char non-Latin single-term anchors (`"マボヤ"`, `"海鞘"`) merged with multi-word English core anchors, asserting `"マボヤの養殖技術"` and `"海鞘养殖技术"` are unpenalized while off-topic CJK titles are penalized.
   - Add a test in `test_m10_criteria_prompt_and_anchor_wiring.py` asserting `build_score_request(..., inclusion_criteria=("  ", ""), exclusion_criteria=("",))` omits the criteria block cleanly.

5. Compliance & Dual Logs:
   - Keep `modules/M10_dedup_and_acquisition_planner/tests/acceptance.golden.txt` completely unchanged.
   - Keep 0 comments/docstrings, <= 300 lines/file, <= 40 lines/fn, strict `mypy`, clean `ruff`.
   - Run `run.bat gate check M10` (must print `GATE: PASS`) and `run.bat verify M10` (must print `M10 ACCEPTANCE: PASS`).
   - Update/write a fresh newest-sorting `modules/M10_dedup_and_acquisition_planner/agent-logs/U-<UTC>-U02.md` with all 7 required headings and the exact fresh hash from `run.bat gate tree-hash M10`.
   - Note: Full `run.bat gate` timed out at 1800s (exit 124) during Round 1 orchestrator verification (an unrelated Windows `pypdfium2` access violation was also observed when importing M13/M15 tests under concurrent host load); ensure full `run.bat gate` exits 0 in the next verification pass.

## Non-Coder Test Checklist

### Non-Coder Verification Checklist (U02 — M10 Symmetric Multilingual Anchors & Criteria Prompt)

Run all commands from the repository root (`C:\Users\augustto310436\00_APPS_AUGUSTTO\RAG_forge`) in PowerShell after the Fix turn lands.

1. **M10 Module Quality Gate (lint, formatting, strict types, 0 comments, line limits, hash check):**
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

4. **Valid Input Test (Single-word English topic + multilingual Portuguese/Dutch/German/French/Spanish + CJK on-topic matching with realistic multi-word queries and `prompt_language="pt"`):**
   ```powershell
   .runtime\venv\Scripts\pytest.exe -c pyproject.toml --rootdir . modules/M10_dedup_and_acquisition_planner/tests/test_m10_symmetric_lexical_anchors.py modules/M10_dedup_and_acquisition_planner/tests/test_m10_criteria_prompt_and_anchor_wiring.py -v
   ```
   - **Expected:** Exits `0`, all tests `PASSED` (0 failed, 0 skipped), confirming:
     - `"Many Voices One Song: Shared Power with Sociocracy"` is kept unpenalized.
     - Portuguese/Dutch/German/French/Spanish titles pass against realistic multi-word localized queries (including when `prompt_language="pt"` and core themes are in English).
     - On-topic CJK/Arabic/Cyrillic titles (including 2–3 character CJK anchors like `"マボヤ"` / `"海鞘"`) pass without penalty.
     - `Inclusion criteria:` and `Exclusion criteria:` appear in the LLM prompt when provided.

5. **Invalid / Edge-Case Input Test (off-topic multilingual & non-Latin penalty + blank criteria strings + untouched golden file):**
   ```powershell
   .runtime\venv\Scripts\python.exe -c "from m10_acquisition_planner.anchors import build_anchor_index, passes_lexical_anchor; from m10_acquisition_planner.prompts import build_score_request; from m10_acquisition_planner.merging import deduplicate; from m10_acquisition_planner.selftest.builders import candidate; idx = build_anchor_index(('Sociocracy', 'dynamic governance'), {'pt': 'Sociocracia governanca dinamica\nModelos sociocracia organizacoes', 'zh': '社会民主管理 共识决策\n社会民主管理 组织实施'}, 'pt'); assert passes_lexical_anchor('Sociocracia: um guia pratico para organizacoes', idx.anchors_for('pt')); assert not passes_lexical_anchor('Receitas tradicionais de bolo de cenoura', idx.anchors_for('pt')); assert not passes_lexical_anchor('红烧肉的家常做法', idx.anchors_for('zh')); req = build_score_request('Sociocracy', ('consent',), deduplicate((candidate('Sociocracy', 'https://a.org/1'),)), inclusion_criteria=('  ', ''), exclusion_criteria=('',)); assert 'criteria' not in req.user_prompt.casefold(); print('EDGE CASES: PASS')"
   ```
   - **Expected:** Exits `0` and prints `EDGE CASES: PASS` (off-topic Portuguese and Chinese texts are rejected/penalized rather than given a free pass, on-topic Portuguese passes, and blank criteria strings emit no criteria block).

6. **Verify M10 Source Tree Hash matches latest agent log & working tree is clean:**
   ```powershell
   .runtime\venv\Scripts\rag-forge-gate.exe tree-hash M10
   Get-Content (Get-ChildItem modules\M10_dedup_and_acquisition_planner\agent-logs\U-*.md | Sort-Object Name | Select-Object -Last 1)
   ```
   - **Expected:** The 64-character hex hash printed by `tree-hash M10` matches the `# Source Tree Hash` value inside the newest `U-*-U02.md` log file.
