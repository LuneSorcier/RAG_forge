# 04: M04 Embedding Engine

Status: ready-for-agent
Blocked by: 01, 02
Golden SHA-256: ff21708522dab6b31c804975a83ab68d40d014e173be1f5f2bc40ad1c3bb84fd

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M04 — Embedding Engine". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Turns text into vectors on the local CPU with fastembed, keeps the model in `paths.models_dir/fastembed`, and counts tokens for chunk sizing.

- **Rules:** 
  - **Model registration:**
    - If `TextEmbedding.list_supported_models()` lists the model, use it directly.
    - Otherwise, once per process and only when not yet registered, call `TextEmbedding.add_custom_model(model="intfloat/multilingual-e5-small", pooling=PoolingType.MEAN, normalization=True, sources=ModelSource(hf="intfloat/multilingual-e5-small"), dim=384, model_file="onnx/model.onnx")`.
    - Ticket 04's first task records the ONNX file's SHA-256 in its agent log.
  - **Loading:** with `cache_dir=paths.models_dir/fastembed` and `local_files_only=True`, except inside `fetch_model`.
  - **E5 prefixes:** M04 adds `query: ` or `passage: ` before embedding.
  - **Token counting:** `count_tokens` uses `tokenizers.Tokenizer.from_file(<model folder>/tokenizer.json)`.
  - **Download size:** about 470 MB.

## Interface

- **Folder:** `modules/M04_embedding_engine/`, package `m04_embeddings`
- **Depends On:** M02 (runtime libraries: fastembed, tokenizers).
- **Input Contract:** `embed(texts: Sequence[str], usage: Literal["query", "passage"])`; `count_tokens(text: str) -> int`; settings section `embeddings`.
- **Output Contract:** 
  - **Entry functions:**
    - `api.build_engine(context, model_id: str?) -> EmbeddingEngine`: never downloads; raises `EmbeddingModelUnavailable` when the model is not on disk
    - `api.fetch_model(context, model_id: str?) -> None`
  - **Protocol:** `EmbeddingEngine` with `@property model_id`, `@property dimensions`, `embed(...) -> EmbeddingBatch` and `count_tokens(...)`.
  - **Result:** `EmbeddingBatch(model_id: str, dimensions: int, vectors: tuple[tuple[float, ...], ...])`.
  - **Adapters:**
    - `FastEmbedEngine`
    - `FakeEmbeddingEngine`: each lower-cased word is hashed into one of 384 buckets and the vector is L2-normalised, so cosine similarity measures word overlap
  - **Commands:** `rag-forge-m04 fetch-model` and `self-test`.
  - **Error:** `EmbeddingModelUnavailable(model_id)`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M04 ACCEPTANCE: PASS (8/8 checks)`.

- **Command:** run `run.bat m04 fetch-model` once (it needs internet), then `run.bat verify M04`.
- **Checks (8):**
  1. `[PASS] The model is stored in the app's .runtime\models folder`
  2. `[PASS] Each sentence becomes 384 numbers`
  3. `[PASS] "O gato dorme no sofá" is closer to "The cat sleeps on the couch" than to "Quarterly tax invoice"`
  4. `[PASS] "búsqueda híbrida" is closer to "hybrid search" than to "chocolate cake"`
  5. `[PASS] Works with internet access blocked (offline mode)`
  6. `[PASS] A model name that does not exist is refused with "embedding model not available"`
  7. `[PASS] All automated tests of this module passed`
  8. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M04 ACCEPTANCE: PASS (8/8 checks)`, then `RUNTIME LOG: <path>`.
- **Manual check:** switch off Wi-Fi and run `run.bat verify M04` again. It still ends with PASS.

## Definition of done

- [ ] First step: run `run.bat gate new-module M04 embedding_engine`.
- [ ] Before writing code, the check sentences above are committed, one per line in this order, as `modules/M04_embedding_engine/tests/acceptance.golden.txt`. `run.bat verify M04` refuses to run if that file changes.
- [ ] `run.bat gate check M04` ends with `GATE: PASS`.
- [ ] `run.bat verify M04` ends with `M04 ACCEPTANCE: PASS (8/8 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M04_embedding_engine/agent-logs/04-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M04`.

## Comments
