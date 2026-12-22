# U02: Symmetric Multilingual Lexical Anchor & Inclusion/Exclusion Criteria in LLM Ranking

Mode: update
Modules: M10
Blocked by: U01
Allowed paths: uv.lock
Pre-verify: none
Reference docs: docs/rag-forge-sociocracy-audit-and-improvement-report.md

## Goal

Fix the RC-4 / P0.2 asymmetric lexical anchor bug in `M10/selection.py` that dropped single-word core topics (like `"Sociocracy"`), penalized all non-English Latin-script candidates (`pt`, `nl`, `de`, `fr`, `es`, `it`, `pl`, `tr`) by 55%, and gave non-Latin scripts a free pass; also pass `inclusion_criteria` and `exclusion_criteria` into the `M10` LLM scoring prompt (`prompts.py`).

## Requirements

- Write failing regression tests first (TDD) in `modules/M10_dedup_and_acquisition_planner/tests/` reproducing:
  1. A single-word core topic (`"Sociocracy"`) matching an English title (`"Many Voices One Song: Shared Power with Sociocracy"`) without penalty.
  2. A Portuguese/Dutch/German/French/Spanish candidate matching its localized query anchor (`"Sociocracia"`, `"Sociocratie"`, `"Soziokratie"`) without being penalized against English-only phrases.
  3. An off-topic non-Latin candidate (e.g., Chinese/Arabic text unrelated to the localized Chinese/Arabic anchor) receiving the lexical anchor penalty rather than an automatic `return True` free pass.
  4. `build_score_request()` including `inclusion_criteria` and `exclusion_criteria` in the prompt when provided, while staying backward-compatible when omitted.
- **`modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/selection.py` & `planner.py`:**
  - Preserve single-token high-specificity core theme terms (length `>= 4`, non-stopword) as valid anchors in `_extract_anchors` rather than silently dropping them when multi-word phrases exist.
  - Remove the asymmetric `anchor_is_latin != _has_latin_letters(candidate_text)` bypass in `_passes_lexical_anchor`.
  - Pass per-language localized anchor texts (from `_localized_query_map(brief)`) into `combine_scores()` (defaulting to empty mapping for backward compatibility) so each candidate is checked symmetrically against anchors in its own language when available (or the brief's core anchors when in the prompt language or language is unknown), with script-safe substring/token matching that works cleanly for both Latin and non-Latin (CJK, Arabic, Cyrillic, etc.) scripts.
- **`modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/prompts.py` & `scoring.py`:**
  - Extend `build_score_request()` with optional backward-compatible parameters `inclusion_criteria: Sequence[str] = ()` and `exclusion_criteria: Sequence[str] = ()` and wire `brief.inclusion_criteria` and `brief.exclusion_criteria` from `planner.py` through `score_with_llm()`.
- Obey all M01 rules (0 comments or docstrings, `<=300` lines/file, `<=40` lines/fn, `mypy --strict`, strict module DAG).
- Preserve `modules/M10_dedup_and_acquisition_planner/tests/acceptance.golden.txt` unchanged.

## Definition of Done

- [ ] Regression tests pass covering single-word anchors, Latin-script multilingual matching, non-Latin penalty enforcement, and inclusion/exclusion prompt wiring.
- [ ] `run.bat gate check M10` -> `GATE: PASS`.
- [ ] `run.bat verify M10` -> `M10 ACCEPTANCE: PASS`.
- [ ] Chronological agent log `U-<UTC>-U02.md` written in `M10` `agent-logs/` with fresh Source Tree Hash.
