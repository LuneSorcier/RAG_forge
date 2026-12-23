# U07: High-Signal Book Providers (Google Books, DOAB/OAPEN, OpenAlex Books) & Book Slot Quotas

Mode: update
Modules: M07, M08, M10, M15
Blocked by: U06
Allowed paths: config/runtime_config.example.yaml, uv.lock
Pre-verify: none
Reference docs: docs/rag-forge-sociocracy-audit-and-improvement-report.md

## Goal

Implement P1.2 to solve the 0-book problem across Knowledge Packs: add Google Books API and DOAB/OAPEN book providers in `M08`, add an OpenAlex cited-books pass in `M07`, query `canonical_work_queries` alongside `book_queries`, and reserve configurable book slot quotas in `M10` so journal databases cannot crowd out foundational books.

## Requirements

- Write failing regression tests first (TDD) in `M07`, `M08`, `M10`, and `M15`.
- **M08 (`modules/M08_book_archive_harvesters/src/m08_books_archives/`):**
  - Add `GoogleBooksProvider` (`name = "google_books"`, `source_kinds = ("book",)`, public Volumes API `https://www.googleapis.com/books/v1/volumes`) extracting title, subtitle, authors, publication year, ISBN-13, description snippet, `infoLink` as `landing_url`, and open `pdf.downloadLink` / `epub.downloadLink` when available.
  - Add `DoabOapenProvider` (`name = "doab_oapen"`, `source_kinds = ("book",)`, OAPEN/DOAB public REST search API) extracting open-access academic books with ISBN/DOI, landing URL, and open PDF/EPUB bitstream links when present.
  - Ensure all `M08` book providers (`open_library`, `internet_archive`, `google_books`, `doab_oapen`) also query `query.canonical_work_queries` (deduplicated, with per-query error isolation from U04) so LLM-nominated foundational books (e.g., *Many Voices One Song*) are searched directly by title/author.
  - Register `GoogleBooksProvider` and `DoabOapenProvider` in `factory.py`. Updating `modules/M08_book_archive_harvesters/tests/test_api_and_selftest.py` where it previously pinned only `["open_library", "internet_archive"]` is explicitly authorized, while keeping `acceptance.golden.txt` untouched.
- **M07 (`modules/M07_scholarly_harvesters/src/m07_scholarly/`):**
  - Enhance `OpenAlexProvider` to run a focused high-citation book/monograph pass (`filter=type:book|monograph`, `sort=cited_by_count:desc`) on `query.mandatory_anchors` and `query.canonical_work_queries` (when non-empty, with per-query error isolation) and emit `source_kind="book"` for OpenAlex works with `type in {"book", "monograph"}`.
- **M10 (`modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/`):**
  - Add `min_book_share: float = 0.15` (`0.0 <= value <= 1.0`, non-bool) to `RankingSettings` and mirror `min_book_share: 0.15` under `ranking:` in `config/runtime_config.example.yaml`.
  - Update `choose_slots()` (keeping `min_book_share: float = 0.0` default on the helper signature for existing direct callers) so when qualifying `source_kind == "book"` candidates exist, up to `ceil(min_book_share * source_budget)` primary slots are reserved for top-ranked books while still honoring `max_language_share`.
- **M15 (`modules/M15_pipeline_orchestrator/src/m15_pipeline/`):**
  - Confirm `production_planning()` wires all updated `M07`/`M08` providers cleanly and verify end-to-end integration tests with book candidates surviving into the plan.
- Obey all M01 rules (0 comments or docstrings, `<=300` lines/file, `<=40` lines/fn, `mypy --strict`, strict module DAG).
- Preserve `acceptance.golden.txt` unchanged in `M07`, `M08`, `M10`, and `M15`.

## Definition of Done

- [ ] TDD tests cover `GoogleBooksProvider`, `DoabOapenProvider`, `canonical_work_queries` lookup, OpenAlex `type:book` high-citation pass, and `M10` `min_book_share` slot reservation.
- [ ] `run.bat gate check M07`, `M08`, `M10`, `M15` -> `GATE: PASS`.
- [ ] `run.bat verify M07`, `M08`, `M10`, `M15` -> `ACCEPTANCE: PASS`.
- [ ] Chronological agent logs `U-<UTC>-U07.md` written in `M07`, `M08`, `M10`, and `M15` `agent-logs/` with fresh Source Tree Hashes.
