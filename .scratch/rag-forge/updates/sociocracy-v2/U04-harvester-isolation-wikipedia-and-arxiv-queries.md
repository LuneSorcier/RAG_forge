# U04: Per-Language/Per-Query Harvester Isolation, Wikipedia Entity Queries & arXiv Syntax

Mode: update
Modules: M07, M08, M09
Blocked by: U03
Allowed paths: uv.lock
Pre-verify: none
Reference docs: docs/rag-forge-sociocracy-audit-and-improvement-report.md

## Goal

Fix RC-6 / P0.4 across `M07`, `M08`, and `M09` so a single failed language or malformed payload (like `th.wikipedia.org`) never wipes out valid candidates harvested from all other languages, fix Wikipedia to search concise entity/concept queries instead of 8-word academic sentences, and fix arXiv's multi-word `all:` query syntax.

## Requirements

- Write failing regression tests first (TDD) in `M07`, `M08`, and `M09` demonstrating partial-language failure survival AND total-failure propagation.
- **Per-`(language, term)` error isolation across `M07`, `M08`, and `M09`:**
  - In `WikipediaProvider` (`M09`), `OpenAlexProvider`, `CrossrefProvider`, `DoajProvider`, `SemanticScholarProvider` (`M07`), and `OpenLibraryProvider`, `InternetArchiveProvider` (`M08`):
    - Catch `(ProviderHttpError, ProviderResponseInvalid, ProviderTimeout, ProviderRateLimited)` around each individual `(language, term)` fetch, emit a structured `WARNING` event via `RunLogger` (with provider, language, and error class), and continue harvesting the remaining terms/languages.
    - **Total-failure preservation rule:** If **every** attempted call for that provider failed (zero successful calls and at least one failure), re-raise the last caught error so existing outage / rate-limit / damaged-payload acceptance checks (`check_archive_outage`, `check_damaged_open_library`, Semantic Scholar 429, etc.) continue to report the exact expected failure status!
- **Wikipedia concise query construction (`modules/M09_community_web_harvesters/src/m09_community_web/providers_wikipedia.py`):**
  - Update `_wikipedia_terms()` to derive concise, deduplicated concept/entity search terms (preferring shorter queries / stripped phrases rather than long multi-clause `academic_queries` sentences that fail MediaWiki implicit-AND search), while keeping deterministic offline test behavior intact.
- **arXiv query syntax (`modules/M07_scholarly_harvesters/src/m07_scholarly/providers_arxiv.py`):**
  - Fix multi-word `search_query` construction so multi-token queries are properly quoted or explicitly grouped with `AND` (`all:"..."` or `all:t1 AND all:t2`) instead of ungrouped `all:word1 word2 ...`, updating `M07` unit tests/replay fixtures only where request params change while preserving `acceptance.golden.txt`.
- Obey all M01 rules (0 comments or docstrings, `<=300` lines/file, `<=40` lines/fn, `mypy --strict`, strict module DAG).
- Preserve `acceptance.golden.txt` unchanged in `M07`, `M08`, and `M09`.

## Definition of Done

- [ ] TDD tests prove partial failure (e.g., 1 failing language out of 2) preserves results from the succeeding language and logs a warning, while total failure still raises the provider exception.
- [ ] TDD tests prove concise Wikipedia queries and properly formatted arXiv `search_query` params.
- [ ] `run.bat gate check M07`, `M08`, `M09` -> `GATE: PASS`.
- [ ] `run.bat verify M07`, `M08`, `M09` -> `ACCEPTANCE: PASS`.
- [ ] Chronological agent logs `U-<UTC>-U04.md` written in `M07`, `M08`, and `M09` `agent-logs/` with fresh Source Tree Hashes.
