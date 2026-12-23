# U03: Open Library `ia` Links & Internet Archive Ranked Search (`M08`)

Mode: update
Modules: M08
Blocked by: none
Allowed paths: uv.lock
Pre-verify: none
Reference docs: docs/rag-forge-sociocracy-audit-and-improvement-report.md

## Goal

Fix RC-2 / P0.3 in `M08` so `OpenLibraryProvider` actually populates Internet Archive download URLs (`ia` field) and ranks/queries books effectively, and `InternetArchiveProvider` switches from the unranked bulk `/services/search/v1/scrape` endpoint to ranked `/advancedsearch.php`.

## Requirements

- Write failing regression tests first (TDD) in `modules/M08_book_archive_harvesters/tests/` before implementing changes.
- **Open Library (`modules/M08_book_archive_harvesters/src/m08_books_archives/providers_open_library.py`):**
  - Add `ia`, `edition_count`, and `ratings_average` to `OPEN_LIBRARY_FIELDS` so `_valid_ia_ids()` populates Archive.org PDF/details links in `open_download_urls` for `ebook_access == "public"` works.
  - Sort/prioritize returned Open Library documents using `edition_count` (descending, preserving original order as tie-breaker) so canonical/widely-published books surface ahead of obscure editions.
  - Clean/normalize overly long query terms cleanly while preserving `language:<iso3>` filtering required by `check_russian_open_library` (`language:rus`) in `selftest/checks.py`.
- **Internet Archive (`modules/M08_book_archive_harvesters/src/m08_books_archives/providers_internet_archive.py`):**
  - Switch `ARCHIVE_SEARCH_URL` from `https://archive.org/services/search/v1/scrape` to `https://archive.org/advancedsearch.php` with `output=json`, `rows=<limit>`, `fl[]` / `fields` (preserving `identifier`, `title`, `creator`, `date`, `language`, `licenseurl`, `description`, `isbn`), and relevance/downloads ranking (`sort[]=downloads desc` or equivalent clean query params).
  - Parse the `/advancedsearch.php` response structure (`response.docs`) cleanly (and keep strict validation via `require_json_object` / `require_json_list` so damaged payloads still raise `ProviderResponseInvalid`).
- **Tests & Fixtures Policy (Explicitly Authorized):**
  - Updating `EXPECTED_OPEN_LIBRARY_FIELDS` / `ARCHIVE_FIELDS` assertions in `modules/M08_book_archive_harvesters/tests/test_isbn_and_archive_links.py` and `test_providers.py`, and updating replay fixture request keys/payloads under `modules/M08_book_archive_harvesters/tests/fixtures/` to match the new `fields` and `/advancedsearch.php` endpoint is explicitly in scope.
  - Do **NOT** modify `modules/M08_book_archive_harvesters/tests/acceptance.golden.txt`; all 7 golden acceptance checks (including `check_russian_open_library`, `check_archive_outage`, `check_damaged_open_library`) must continue to pass verbatim.
- Obey all M01 rules (0 comments or docstrings, `<=300` lines/file, `<=40` lines/fn, `mypy --strict`, strict module DAG).

## Definition of Done

- [ ] Regression tests verify `ia` is requested and produces open Archive.org PDF/details URLs, `edition_count` ranking works, and Internet Archive uses `/advancedsearch.php` (`response.docs`).
- [ ] `run.bat gate check M08` -> `GATE: PASS`.
- [ ] `run.bat verify M08` -> `M08 ACCEPTANCE: PASS`.
- [ ] Chronological agent log `U-<UTC>-U03.md` written in `M08` `agent-logs/` with fresh Source Tree Hash.
