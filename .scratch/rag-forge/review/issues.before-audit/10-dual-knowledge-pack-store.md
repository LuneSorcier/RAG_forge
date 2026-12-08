# 10: M10 Dual Knowledge Pack Store

**What to build:** An atomic dual-format Knowledge Pack persistence and Hybrid Retrieval module that writes every validated source into a self-contained relocatable topic directory containing both a single-file SQLite (`FTS5` + `sqlite-vec`) hybrid index and an AI-ready structured corpus (hierarchical Markdown per source, append-atomic chunk JSONL ledger, and Provenance Manifest), guarantees single-transaction commit durability prior to raw-file deletion, tracks committed Canonical Source Identities for crash-safe resumability, and answers local Hybrid Retrieval queries via Reciprocal Rank Fusion over BM25 and dense cosine similarity.

**Blocked by:** 01: M01 Quality Gate and Workspace Guard, 02: M02 Runtime Config and Observability, 03: M03 LLM and Embedding Engine, 09: M09 Content Extractor OCR and Chunker

**Status:** ready-for-agent

- [ ] Committing a validated extraction outcome atomically writes chunks, vectors, Markdown document, chunk JSONL entries, and Provenance Manifest updates while recording the embedding model ID and vector dimension in pack metadata.
- [ ] Simulating a mid-commit failure leaves the SQLite index, chunk ledger, and Provenance Manifest completely consistent with zero half-written records.
- [ ] Querying a committed Knowledge Pack via Hybrid Retrieval returns ranked citation-backed passages fusing BM25 keyword matches and dense semantic matches, even after moving the entire Knowledge Pack directory to a new disk path.
- [ ] Resumability lookup accurately distinguishes already-committed Canonical Source Identities from pending or previously failed entries.
- [ ] Module passes its deterministic CLI acceptance test against real temporary SQLite files and clears the M01 quality gate.
