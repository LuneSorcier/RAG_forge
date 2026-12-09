# 14: M14 Knowledge Pack Store

Status: ready-for-agent
Blocked by: 01, 02, 04
Golden SHA-256: 2445f07eea94fed1b221deb6fc2f582642098b122c1a1337ec6662c66c898d07

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M14 — Knowledge Pack Store". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Sole writer of `knowledge-bases/`, persisting committed sources and outcomes transactionally in single-file SQLite (`FTS5` + `sqlite-vec`), regenerating Markdown/JSONL/manifest exports, and serving Hybrid Retrieval.

- **Rules:** - **Schema** (`pack_format_version` "1"):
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
- **Input Contract:** - **Open request:** `PackOpenRequest(topic_slug: str, canonical_title: str, brief_hash: str, execution_mode: ExecutionMode = "full_auto")` (persists `execution_mode` in `pack_meta` so `resume` knows the pack's mode).
  - **Records:**
    - `ChunkInput(chunk_index: int, heading_path: tuple[str, ...], page_start: int | None, page_end: int | None, text: str)`
    - `SourceCommitRecord(canonical_id: CanonicalSourceId, title: str, authors: tuple[str, ...], publication_year: int | None, doi: str | None, isbn: str | None, arxiv_id: str | None, license_label: str | None, source_kind: SourceKind, acquisition_channel: Literal["open_link", "open_access_locator", "extended_access"], resolved_url: str, sha256_hex: str, byte_size: int, verdict_code: Literal["VALID_EMBEDDED_TEXT", "VALID_OCR_TEXT"], language: LanguageCode | None, linked_documents: tuple[str, ...], full_markdown: str, chunks: tuple[ChunkInput, ...])`
    - `SourceOutcomeRecord(canonical_id: CanonicalSourceId, title: str, authors: tuple[str, ...], source_kind: SourceKind, outcome: Literal["rejected", "skipped_unavailable", "deferred_human", "failed"], reason_code: str, detail: str, publication_year: int | None = None, doi: str | None = None, isbn: str | None = None, arxiv_id: str | None = None, license_label: str | None = None, language: LanguageCode | None = None, acquisition_channel: Literal["open_link", "open_access_locator", "extended_access"] | None = None, resolved_url: str | None = None, sha256_hex: str | None = None, byte_size: int | None = None, verdict_code: str | None = None)`
  - **Query:** `HybridQueryRequest(query_text: str, top_k: int | None = None)` (`None` means `default_top_k`; larger values are capped at `max_top_k`).
  - **Settings:** section `retrieval` (`RetrievalSettings`).
- **Output Contract:** - **Entry functions:**
    - `api.pack_exists(context: RuntimeContext, topic_slug: str) -> bool`
    - `api.open_pack_writer(context: RuntimeContext, request: PackOpenRequest, engine: EmbeddingEngine) -> AbstractContextManager[PackWriter]`
    - `api.delete_pack(context: RuntimeContext, topic_slug: str) -> None`: `demo-` slugs only, otherwise `PackDeleteRefused`
    - `api.open_pack_reader(context: RuntimeContext, topic_slug: str, engine_factory: Callable[[str, int], EmbeddingEngine | None]) -> PackReader`
    - `api.default_engine_factory(context: RuntimeContext) -> Callable[[str, int], EmbeddingEngine | None]`: wraps M04 `build_engine`
    - `api.list_packs(context: RuntimeContext) -> tuple[PackSummary, ...]`
    - `api.check_sqlite_capabilities() -> SqliteCapabilities`: read-only probe over an in-memory SQLite connection using `connection.py`
    - `api.write_sample_pack(context: RuntimeContext, topic_slug: str) -> PackSummary`: 3 committed sources and 1 rejected, built with M04's fake engine, for the M14, M15 and M18 self-tests
  - **`PackWriter` (`Protocol`):**
    - `committed_ids() -> frozenset[CanonicalSourceId]`
    - `recorded_outcomes() -> tuple[OutcomeSummary, ...]`
    - `commit_source(record: SourceCommitRecord) -> CommitReceipt`
    - `record_outcome(record: SourceOutcomeRecord) -> None`
    - `save_plan_text(text: str) -> None` and `load_plan_text() -> str | None`
    - `seal() -> None`: regenerates every export (writing each to a temporary file and renaming it into place) and records `sealed_utc`
  - **`PackReader` (`Protocol`, read-only):**
    - `search(request: HybridQueryRequest) -> HybridQueryResponse`
    - `list_sources() -> tuple[SourceSummary, ...]`
    - `get_source_markdown(canonical_id: CanonicalSourceId) -> str | None`
    - `get_manifest() -> ProvenanceManifest`
    - `summary() -> PackSummary`
  - **Receipts, capabilities & summaries:**
    - `CommitReceipt(canonical_id: CanonicalSourceId, chunk_count: int, corpus_file: str)`
    - `SqliteCapabilities(fts5_available: bool, vec_available: bool, detail: str | None = None)`
    - `type PackSourceOutcome = Literal["committed", "rejected", "skipped_unavailable", "deferred_human", "failed"]`
    - `PackSummary(topic_slug: str, canonical_title: str, source_count: int, chunk_count: int, embedding_model: str, execution_mode: ExecutionMode, sealed: bool)`
    - `SourceSummary(canonical_id: CanonicalSourceId, title: str, outcome: PackSourceOutcome, chunk_count: int)`
    - `OutcomeSummary(canonical_id: CanonicalSourceId, outcome: PackSourceOutcome)`
  - **Manifest & export models:**
    - `ProvenanceCounts(committed: int, rejected: int, skipped_unavailable: int, deferred_human: int, failed: int)`
    - `ProvenanceSourceEntry(canonical_id: CanonicalSourceId, title: str, authors: tuple[str, ...], publication_year: int | None, doi: str | None, isbn: str | None, arxiv_id: str | None, license_label: str | None, source_kind: SourceKind, language: LanguageCode | None, outcome: PackSourceOutcome, reason_code: str | None, acquisition_channel: Literal["open_link", "open_access_locator", "extended_access"] | None, resolved_url: str | None, sha256_hex: str | None, byte_size: int | None, verdict_code: str | None, chunk_count: int, corpus_file: str | None, recorded_utc: str)`
    - `ProvenanceManifest(pack_format_version: Literal["1"], topic_slug: str, canonical_title: str, brief_hash: str, embedding_model: str, embedding_dimensions: int, created_utc: str, sealed_utc: str | None, counts: ProvenanceCounts, sources: tuple[ProvenanceSourceEntry, ...])`
    - `ChunkLedgerRow(chunk_id: str, canonical_id: CanonicalSourceId, chunk_index: int, heading_path: tuple[str, ...], page_start: int | None, page_end: int | None, token_count: int, text: str)` (one JSON object per line in `chunks.jsonl`)
  - **Search results:**
    - `HybridSearchHit(chunk_id: str, canonical_id: CanonicalSourceId, source_title: str, heading_path: tuple[str, ...], page_start: int | None, score: float, keyword_rank: int | None, semantic_rank: int | None, snippet: str)`
    - `HybridQueryResponse(topic_slug: str, embedding_model: str, retrieval_mode: Literal["hybrid", "keyword_only"], hits: tuple[HybridSearchHit, ...])`
  - **Settings model:** `RetrievalSettings`.
  - **Errors:** `PackStoreUnavailable(message: str)` and `PackDeleteRefused(topic_slug: str)`.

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
