# U01: LLM Rate-Limit Backoff, Partial Verdict Retention & Post-Ranking Enrichment

Mode: update
Modules: M03, M10
Blocked by: none
Allowed paths: config/runtime_config.example.yaml, uv.lock
Pre-verify: none
Reference docs: docs/rag-forge-sociocracy-audit-and-improvement-report.md

## Goal

Eliminate the RC-3 / P0.1 failure cascade where a single HTTP `429`/`503` during LLM ranking discards all already-scored batches and where Unpaywall/OpenAlex enrichment wastes 16+ minutes on unranked candidates before LLM filtering.

## Requirements

- Write failing unit/regression tests first (TDD) in `M03` and `M10` before editing production code.
- **M03 (`modules/M03_llm_gateway/src/m03_llm_gateway/`):**
  - Update `transport.py` and `openai_gateway.py` to honor HTTP `Retry-After` headers (numeric seconds or HTTP-date, capped at `60.0` seconds) on transient `429`/`503` errors.
  - Increase default transient retries from `2` to `5` with true exponential backoff plus jitter (`2s, 4s, 8s, 16s, 32s`, capped at `60s`), while keeping the sleep/backoff function or base delay cleanly injectable/configurable so unit tests and `M03` selftests run instantaneously without real sleeps.
  - Add an optional `min_request_interval_seconds: float = 0.0` pacing setting to `LlmSettings` (strictly `>= 0.0`, non-bool, backward-compatible default `0.0`) to space consecutive LLM requests when configured.
  - Emit structured, secret-redacted `RunLogger` events on transient retry backoff and pacing waits.
- **M10 (`modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/`):**
  - **Swap enrichment order in `planner.py`:** run cosine shortlisting -> LLM relevance scoring -> score combination, filtering, and slot selection (`choose_slots`) -> **then** run `enrich_open_links` ONLY on the kept planned items (`primary + reserve`), rather than enriching the entire unranked shortlist upfront. Update any existing `M10` unit tests that assumed enrichment ran on dropped items.
  - **Partial LLM verdict retention (`contracts.py`, `scoring.py`, `selection.py`, `planner.py`):**
    - Extend `RankingMode` to `Literal["embedding_plus_llm", "hybrid_partial", "embedding_only"]`.
    - Update `AcquisitionPlan._check_ranking_mode` so `"embedding_plus_llm"` requires all items to have `llm_score is not None`, `"embedding_only"` requires all items to have `llm_score is None`, and `"hybrid_partial"` requires at least one item with `llm_score is not None` and allows mixed scored/unscored items.
    - In `score_with_llm()`, retain verdicts from all completed batches when a later batch fails with `LlmUnavailable`/`LlmInvalidOutput` instead of returning `None` and discarding earlier batches; fall back to `"embedding_only"` only when zero batches succeeded. For unscored tail items under `"hybrid_partial"`, apply the embedding-only scoring rule and threshold while keeping LLM-scored items on the combined `0.5 * cosine + 0.5 * llm` score.
    - Add an in-memory batch result cache keyed by SHA-256 of the normalized batch request payload inside `score_with_llm()` (caching only successful verdicts, never failures).
  - Raise default `RankingSettings.llm_batch_size` from `10` to `20` and update `ranking.llm_batch_size` in `config/runtime_config.example.yaml` to `20`.
- Obey all M01 rules (0 comments or docstrings, `<=300` lines/file, `<=40` lines/fn, `mypy --strict`, strict module DAG).
- Preserve `modules/M03_llm_gateway/tests/acceptance.golden.txt` and `modules/M10_dedup_and_acquisition_planner/tests/acceptance.golden.txt` unchanged.

## Definition of Done

- [ ] TDD regression tests cover `Retry-After` + exponential backoff in `M03`, partial LLM retention (`hybrid_partial`) + zero-batch `embedding_only` fallback + batch cache + post-ranking enrichment order in `M10`.
- [ ] `run.bat gate check M03` and `run.bat gate check M10` -> `GATE: PASS`.
- [ ] `run.bat verify M03` -> `M03 ACCEPTANCE: PASS` and `run.bat verify M10` -> `M10 ACCEPTANCE: PASS`.
- [ ] Chronological agent logs `U-<UTC>-U01.md` written in both `M03` and `M10` `agent-logs/` with fresh Source Tree Hashes.
