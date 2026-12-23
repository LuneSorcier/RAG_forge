# U08: Canonical Reading List (GASEO Resource Channel) & Local PDF/EPUB Import

Mode: update
Modules: M14, M15, M17
Blocked by: U05, U07
Allowed paths: uv.lock
Pre-verify: none
Reference docs: docs/rag-forge-sociocracy-audit-and-improvement-report.md

## Goal

Implement RC-9 / P1.3 (GASEO Non-Substitution Principle): persist a structured **Canonical Bibliography / Reading List** (`canonical_bibliography` table + `reading_list.md`) inside every Knowledge Pack so authoritative books and papers that cannot be auto-downloaded remain visibly cataloged with ISBN/DOI/WorldCat/Open Library/publisher links, and allow operators to attach a local PDF/EPUB/Markdown file into an existing Knowledge Pack via `M15` and `M17`.

## Requirements

- Write failing regression tests first (TDD) in `M14`, `M15`, and `M17` covering both happy paths and security/edge cases (unsupported extensions, path traversal, J3 staging cleanup).
- **M14 (`modules/M14_knowledge_pack_store/src/m14_knowledge_store/`):**
  - Extend `AcquisitionChannel` in `contracts.py` to include `"local_import"` (preserving `"open_link"`, `"open_access_locator"`, `"extended_access"`).
  - Add frozen Pydantic models `ReadingListEntry` (`canonical_id`, `title`, `authors`, `publication_year`, `source_kind`, `isbn`, `doi`, `rationale`, `status: Literal["full_text_indexed", "cataloged_full_text_needed"]`, `lookup_links: tuple[str, ...]`) and `ReadingListView` (`topic_slug`, `entries`).
  - Add a `canonical_bibliography` SQLite table in `schema.py` (created idempotently via `CREATE TABLE IF NOT EXISTS` so existing packs open seamlessly), methods on `PackWriter` / `PackReader` to upsert/read reading-list entries, and automatic deterministic `reading_list.md` rendering inside the pack folder whenever entries are updated or the pack is sealed.
  - Ensure `commit_source()` upgrades an existing `skipped_unavailable` / `deferred_human` / `failed` source (and its `canonical_bibliography` entry) to `committed` / `"full_text_indexed"` cleanly on local import.
- **M15 (`modules/M15_pipeline_orchestrator/src/m15_pipeline/`):**
  - Record planned books and canonical/high-authority sources into `M14`'s `canonical_bibliography` during build/acquisition, generating verified external lookup links (WorldCat `https://search.worldcat.org/isbn/{isbn}`, Open Library `https://openlibrary.org/isbn/{isbn}`, Google Books search/link, DOI `https://doi.org/{doi}`, landing URL) and syncing status (`full_text_indexed` vs `cataloged_full_text_needed`).
  - Add `GetReadingListCommand` (`kind: "reading_list"`) and `ImportLocalSourceCommand` (`kind: "import_local_source"`, accepting `topic_slug`, `file_path`, optional `canonical_id`, `title`, `authors`, `isbn`, `doi`, `source_kind`) to `PipelineCommand` / `dispatch.py`.
  - `ImportLocalSourceCommand` MUST validate allowed formats (`.pdf`, `.epub`, `.md`, `.txt`), enforce size bounds and `M11` staging-guard hygiene (**strictly preserving J3**: copy/stage at most 1 raw file, extract/chunk via `M13`, commit to `M14`, delete staged copy leaving `0` files in `.staging/`), and never fail silently.
- **M17 (`modules/M17_local_web_ui/src/m17_web_ui/`):**
  - Add token-guarded routes in `routes.py`:
    - `GET /api/packs/{topic_slug}/reading-list` returning `ReadingListView`.
    - `POST /api/packs/{topic_slug}/import` accepting a local file upload (multipart form or bounded file payload with size limit and safe filename handling — never trusting raw client paths!) that stages safely inside a temporary/staging boundary cleaned in `finally:` (preserving J3!) and invokes `M15` `ImportLocalSourceCommand`.
  - Render a **Canonical Reading List** section in the Web UI (`index.html`, `build_views.js`, `build.js`, `style.css` — **zero comments**) showing each entry's status badge (`Full-text indexed` vs `Cataloged — Full-text needed`), rationale, clickable lookup links, and an **"Attach Local PDF/EPUB"** upload control for unindexed entries.
- Strictly preserve J3 staging-guard invariants (`peak <= 1` raw file, `0` at end) in `M15` and `M17`.
- Obey all M01 rules (0 comments or docstrings, `<=300` lines/file, `<=40` lines/fn, `mypy --strict`, strict module DAG).
- Preserve `acceptance.golden.txt` unchanged in `M14`, `M15`, and `M17`.

## Definition of Done

- [ ] TDD tests cover `M14` `canonical_bibliography` + `reading_list.md` + `local_import` status upgrade, `M15` reading-list population + `ImportLocalSourceCommand` (including J3 cleanup & invalid file rejection), and `M17` reading-list/import endpoints & UI.
- [ ] `run.bat gate check M14`, `M15`, `M17` -> `GATE: PASS`.
- [ ] `run.bat verify M14`, `M15`, `M17` -> `ACCEPTANCE: PASS`.
- [ ] Chronological agent logs `U-<UTC>-U08.md` written in `M14`, `M15`, and `M17` `agent-logs/` with fresh Source Tree Hashes.
