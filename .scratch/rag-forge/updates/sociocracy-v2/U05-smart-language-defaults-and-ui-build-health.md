# U05: Smart Default Search Languages & Build Health Diagnostics in Web UI

Mode: update
Modules: M15, M17
Blocked by: U01
Allowed paths: config/runtime_config.example.yaml, uv.lock
Pre-verify: none
Reference docs: docs/rag-forge-sociocracy-audit-and-improvement-report.md

## Goal

Fix RC-5 / RC-10 / P0.6 so the Web UI no longer pre-checks all 33 languages by default and visibly surfaces build health diagnostics (degraded `ranking_mode`, per-provider candidate counts & error statuses, and source rejection reasons) instead of hiding failures behind a generic `partial_with_errors` summary.

## Requirements

- Write failing regression tests first (TDD) in `M15` and `M17` before implementing changes.
- **M15 (`modules/M15_pipeline_orchestrator/src/m15_pipeline/`):**
  - Add a backward-compatible `default_selected_languages: tuple[LanguageCode, ...] = ("en", "pt", "es", "fr", "de", "nl")` setting to `BuildSettings` (and mirror it under `build:` in `config/runtime_config.example.yaml`) and expose `default_selected_languages: tuple[LanguageCode, ...] = ()` on `BuildDefaults` alongside the full `search_languages` list so existing callers stay compatible.
  - Add a compact, frozen Pydantic `ProviderDiagnostic` (`provider_name`, `status`, `candidate_count`, `message`) and backward-compatible diagnostic fields on `BuildSummary` (`ranking_mode: str | None = None`, `provider_diagnostics: tuple[ProviderDiagnostic, ...] = ()`) populated from `HarvestBatch.provider_statuses` and `AcquisitionPlan.ranking_mode` in `build_flow.py` / `summary.py`.
  - Emit a `WarningRaised` SSE event whenever `plan.ranking_mode` degrades to `"embedding_only"` or `"hybrid_partial"`, or when any enabled provider finishes with status `"error"`, `"timeout"`, or `"rate_limited"`.
- **M17 (`modules/M17_local_web_ui/src/m17_web_ui/`):**
  - Update `static/build.js`, `static/build_views.js`, `static/index.html`, and `static/style.css` (with **zero comments** in HTML/CSS/JS):
    - Pre-check ONLY `defaults.default_selected_languages` (falling back to the first 6 languages if empty) instead of ticking all 33 checkboxes.
    - Add quick language preset buttons (`Core 6`, `Western/Academic`, `Global 12`, `All 33`) and display a visible warning note whenever `> 10` languages are ticked.
    - Render a **Build Health Banner** showing `ranking_mode` (prominent warning styling when `embedding_only` or `hybrid_partial`), per-provider counts and non-`ok` status pills, and include `event.reason_code` in each failed/rejected row of `showSourceFinished()`.
- Strictly preserve the J3 staging-guard invariant (`peak <= 1` raw file, `0` at end) in `M15` and `M17`.
- Obey all M01 rules (0 comments or docstrings, `<=300` lines/file, `<=40` lines/fn, `mypy --strict`, strict module DAG).
- Preserve `acceptance.golden.txt` unchanged in `M15` and `M17`.

## Definition of Done

- [ ] Regression tests verify `BuildDefaults.default_selected_languages`, `BuildSummary` diagnostics (`ranking_mode`, `provider_diagnostics`), degraded-mode `WarningRaised` events, and Web UI rendering/presets.
- [ ] `run.bat gate check M15` and `run.bat gate check M17` -> `GATE: PASS`.
- [ ] `run.bat verify M15` -> `M15 ACCEPTANCE: PASS` and `run.bat verify M17` -> `M17 ACCEPTANCE: PASS`.
- [ ] Chronological agent logs `U-<UTC>-U05.md` written in `M15` and `M17` `agent-logs/` with fresh Source Tree Hashes.
