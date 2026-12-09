# Single-File SQLite Hybrid Index, RapidOCR, Multilingual FastEmbed, and Relative Runtime Caches

Status: accepted

We standardize on SQLite (`FTS5` + `sqlite-vec`) for each Knowledge Pack's embedded hybrid index, `rapidocr-onnxruntime` for OCR, `intfloat/multilingual-e5-small` via `fastembed` for offline CPU embeddings, and `./.runtime/` for all browser and model caches.

## Considered Options

- **Hybrid Index:** LanceDB vs. SQLite (`FTS5` + `sqlite-vec`). SQLite provides a single ACID `.sqlite` file per Knowledge Pack, guaranteeing that chunk text, vectors, and committed source state commit atomically inside one transaction immediately before raw-file deletion without multi-file partial-write states.
- **OCR:** `pytesseract` vs. `rapidocr-onnxruntime`. `pytesseract` requires an OS-level Tesseract binary and breaks zero-install `uv` portability across Windows, macOS, and Linux, whereas `rapidocr-onnxruntime` installs as Python/ONNX wheels sharing `onnxruntime` with `fastembed`.
- **Default Embeddings:** `BAAI/bge-small-en-v1.5` vs. `intfloat/multilingual-e5-small`. Multilingual E5 Small runs offline on CPU at 384 dimensions while supporting English, Portuguese, and Spanish prompts and corpora cleanly out of the box.

## Consequences

- Copying the repository folder to another OS preserves 100% relative paths; removing `./.runtime/` before zipping produces a lightweight archive that re-hydrates automatically on first run via `run.bat` or `run.sh`.
- Changing the embedding dimension later requires re-embedding existing Knowledge Packs, so the model identifier and vector dimension are recorded inside each Knowledge Pack's provenance and SQLite metadata table.

## Amendment (2026-12-08, architecture audit)

- **Source of truth:** SQLite holds every committed source and every recorded outcome. The Markdown corpus, chunk ledger, plan and Provenance Manifest are exports that the writer regenerates. No commit has to be atomic across SQLite and plain files.
- **Journal mode:** the default rollback journal with `busy_timeout` keeps the pack to one file. Readers open it read-only.
- **Embedding model:** `intfloat/multilingual-e5-small` downloads about 470 MB once, and may need registering with fastembed's `add_custom_model` (see M04 in `.scratch/rag-forge/spec.md`).
- **OCR:** RapidOCR's default models are Chinese and English. M13 downloads one PP-OCR recognition model per writing system of the configured Search Languages (PP-OCRv5 where one exists, else PP-OCRv3); writing systems without a model are reported. The maintained `rapidocr` package (3.x) with `onnxruntime` replaces the legacy `rapidocr-onnxruntime` distribution, because the per-language PP-OCRv5 models live there.
- **Keyword search in any script (second revision, same day):** FTS5 keeps `unicode61 remove_diacritics 2 categories 'L* N* Co Mn Mc'`, and M14 splits Chinese, Japanese, Korean and Thai into single characters before indexing and querying, so a query word becomes a phrase. The `trigram` tokenizer was rejected because it misses 1- and 2-character words.
- **Module numbers:** they follow the 18-module plan in `.scratch/rag-forge/spec.md`.
