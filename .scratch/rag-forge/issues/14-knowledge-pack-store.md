# 14: M14 Knowledge Pack Store

Status: ready-for-agent
Blocked by: 01, 02, 04
Golden SHA-256: 2445f07eea94fed1b221deb6fc2f582642098b122c1a1337ec6662c66c898d07

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M14 — Knowledge Pack Store". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Sole writer of `knowledge-bases/`.
  - **Source of truth.** `index.sqlite` (SQLite with FTS5 and sqlite-vec) is the single source of truth.
  - **Exports.** The Markdown corpus, chunk ledger, plan and Provenance Manifest are exports. Only the writer regenerates them, writing each to a temporary file and renaming it into place.
  - **Commits.** It commits one source per transaction, and records every other outcome.
  - **Retrieval.** It serves Hybrid Retrieval.

- **Rules:** 
  - **Schema** (`pack_format_version` "1"):
    - `pack_meta(key PRIMARY KEY, value)`
    - `sources(canonical_id PRIMARY KEY, ...manifest fields)`
    - `chunks(rowid INTEGER PRIMARY KEY, chunk_id UNIQUE, canonical_id, chunk_index, heading_path, page_start, page_end, token_count, text)`
    - `chunks_fts USING fts5(search_text, search_heading, tokenize="unicode61 remove_diacritics 2 categories 'L* N* Co Mn Mc'")`, whose rowid is the chunk rowid and whose columns hold `search_form(text)` and `search_form(heading_path)`. Counting combining marks as token characters keeps Devanagari, Bengali, Tamil and Thai vowel signs inside words.
    - `chunk_vectors USING vec0(embedding float[<dimensions>] distance_metric=cosine)`, keyed by the chunk rowid
    - `plan(id PRIMARY KEY CHECK (id = 1), text)`
    - `source_markdown(canonical_id PRIMARY KEY, text)`: each committed source's full Markdown, so `seal()` can regenerate the corpus; `sources` also stores `linked_documents` as a JSON array
  - **Connections.**
    - SQLite's default rollback journal with `busy_timeout = 5000`.
    - Readers open the file with `mode=ro`.
    - Extension loading lives only in `connection.py`.
    - After `seal()`, the pack folder holds `index.sqlite` with no side files.
  - **Search:**
    - **Search form.** `search_form` applies NFKC, removes Arabic short-vowel marks and tatweel (U+064B-U+0652, U+0670, U+0640), and puts a space around every character whose `char_script` is in `UNSPACED_SCRIPTS`, so Chinese, Japanese, Korean and Thai are indexed one character at a time.
    - **Keyword query.** The query is split into words at spaces. Each word passes through `search_form`. A word with no token characters left (for example `-` or `:`) is dropped, and each other word becomes one FTS5 phrase string with any `"` doubled, so a run of unspaced-script characters matches that exact sequence. The phrases are joined with `OR`. Snippets are cut from `chunks.text`, never from the search form.
    - **Candidates.** The top `candidates_per_arm` from FTS5 (bm25) and from vec0 are fused by Reciprocal Rank Fusion: `score = Σ 1 / (rrf_k + rank)`.
    - **Keyword-only mode.** `retrieval_mode` is `keyword_only` when the factory returns `None` for the pack's recorded model, when the dimensions differ, or when sqlite-vec does not load.
  - **Writer refusal.** A writer that cannot load sqlite-vec raises `PackStoreUnavailable("vector search is not available on this computer")`.

## Interface

- **Folder:** `modules/M14_knowledge_pack_store/`, package `m14_knowledge_store`
- **Depends On:** M02, M04 (runtime library: sqlite-vec).
- **Input Contract:** 
  - **Open request:** `PackOpenRequest(topic_slug, canonical_title, brief_hash, execution_mode: ExecutionMode = "full_auto")` (persists `execution_mode` in `pack_meta` so `resume` knows the pack's mode).
  - **Records:**
    - `SourceCommitRecord(canonical_id, title, authors, publication_year: int?, doi?, isbn?, arxiv_id?, license_label?, source_kind, acquisition_channel, resolved_url, sha256_hex, byte_size: int, verdict_code, language: LanguageCode?, linked_documents, full_markdown, chunks: tuple[ChunkInput, ...])`, where `ChunkInput(chunk_index: int, heading_path, page_start: int?, page_end: int?, text)`
    - `SourceOutcomeRecord(canonical_id, title, authors, source_kind, outcome: Literal["rejected", "skipped_unavailable", "deferred_human", "failed"], reason_code, detail, publication_year: int? = None, doi? = None, isbn? = None, arxiv_id? = None, license_label? = None, language: LanguageCode? = None, acquisition_channel? = None, resolved_url? = None, sha256_hex? = None, byte_size: int? = None, verdict_code? = None)`
  - **Query:** `HybridQueryRequest(query_text, top_k: int?)` (`None` means `default_top_k`; larger values are capped at `max_top_k`).
  - **Settings:** section `retrieval`.
- **Output Contract:** 
  - **Entry functions:**
    - `api.pack_exists(context, topic_slug) -> bool`
    - `api.open_pack_writer(context, request, engine) -> AbstractContextManager[PackWriter]`
    - `api.delete_pack(context, topic_slug)`: `demo-` slugs only, otherwise `PackDeleteRefused`
    - `api.open_pack_reader(context, topic_slug, engine_factory: Callable[[str, int], EmbeddingEngine | None]) -> PackReader`
    - `api.default_engine_factory(context)`: wraps M04 `build_engine`
    - `api.list_packs(context) -> tuple[PackSummary, ...]`
    - `api.check_sqlite_capabilities() -> SqliteCapabilities(fts5_available: bool, vec_available: bool, detail?)`: read-only probe over an in-memory SQLite connection using `connection.py`
    - `api.write_sample_pack(context, topic_slug)`: 3 committed sources and 1 rejected, built with M04's fake engine, for the M14, M15 and M18 self-tests
  - **`PackWriter`:**
    - `committed_ids() -> frozenset[CanonicalSourceId]`
    - `recorded_outcomes() -> tuple[OutcomeSummary, ...]`
    - `commit_source(record) -> CommitReceipt(canonical_id, chunk_count: int, corpus_file)`
    - `record_outcome(record)`
    - `save_plan_text(text)` and `load_plan_text() -> str | None`
    - `seal()`: regenerates every export and records `sealed_utc`
  - **`PackReader`** (read-only):
    - `search(request) -> HybridQueryResponse`
    - `list_sources() -> tuple[SourceSummary, ...]`
    - `get_source_markdown(canonical_id) -> str | None`
    - `get_manifest() -> ProvenanceManifest`
    - `summary() -> PackSummary`
  - **Summaries:**
    - `PackSummary(topic_slug, canonical_title, source_count: int, chunk_count: int, embedding_model, execution_mode: ExecutionMode, sealed: bool)`
    - `SourceSummary(canonical_id, title, outcome, chunk_count: int)`
    - `OutcomeSummary(canonical_id, outcome)`
  - **Search results:**
    - `HybridSearchHit(chunk_id, canonical_id, source_title, heading_path, page_start: int?, score: float, keyword_rank: int?, semantic_rank: int?, snippet)`
    - `HybridQueryResponse(topic_slug, embedding_model, retrieval_mode: Literal["hybrid", "keyword_only"], hits: tuple[HybridSearchHit, ...])`
  - **Settings model:** `RetrievalSettings`.
  - **Errors:** `PackStoreUnavailable` and `PackDeleteRefused`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M14 ACCEPTANCE: PASS (16/16 checks)`.

- **Command:** `run.bat verify M14`. Checks 13 and 14 use a separate test-only pack built inside M14's self-test (in the temporary acceptance folder), so the shared sample pack keeps 3 saved sources and 27 text pieces.
- **Checks (16):**
  1. `[PASS] This computer's database engine supports keyword search and meaning-based search`
  2. `[PASS] 3 sample sources saved: 3 Markdown files and 27 text pieces; the manifest lists 3 saved and 1 rejected`
  3. `[PASS] Searching "hybrid search" returns "Sample Source B" first, with its page number`
  4. `[PASS] Searching "busca híbrida" with accents and "busca hibrida" without accents gives the same first result`
  5. `[PASS] A search containing quotes, dashes and colons is answered, not refused`
  6. `[PASS] After moving the pack to another folder, the same search gives the same first result`
  7. `[PASS] A crash while saving a 4th source left nothing half-saved, and the exported files match the database`
  8. `[PASS] After the pack is finished, its database is the single file index.sqlite, with no leftover temporary files beside it`
  9. `[PASS] A pack built with a different embedding model falls back to keyword search instead of giving wrong results`
  10. `[PASS] A second program can search while a save is running`
  11. `[PASS] Every corpus file starts with its title, authors, licence and link`
  12. `[PASS] A test cookie value and the test key appear nowhere in the manifest`
  13. `[PASS] Searching "混合检索" finds the Chinese test text, "ハイブリッド" the Japanese one and "खोज" the Hindi one`
  14. `[PASS] Searching Arabic "بحث" with and without short-vowel marks gives the same first result`
  15. `[PASS] All automated tests of this module passed`
  16. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M14 ACCEPTANCE: PASS (16/16 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M14 knowledge_pack_store`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M14_knowledge_pack_store/tests/acceptance.golden.txt`. `run.bat verify M14` refuses to run if that file changes.
- [ ] `run.bat gate check M14` ends with `GATE: PASS`.
- [ ] `run.bat verify M14` ends with `M14 ACCEPTANCE: PASS (16/16 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M14_knowledge_pack_store/agent-logs/14-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M14`.

## Comments
