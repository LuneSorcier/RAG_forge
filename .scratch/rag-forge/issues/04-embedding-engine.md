# 04: M04 Embedding Engine

Status: ready-for-agent
Blocked by: 01, 02
Golden SHA-256: 683a68cfb316d7dbc80f4a1b51171a5bc4d607ea9ade0c4932d88b9b0d8de3b4

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M04 — Embedding Engine". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Turns text into vectors on the local CPU with fastembed, keeps the model in `paths.models_dir/fastembed`, and counts tokens for chunk sizing.

- **Rules:** - **Model registration:**
    - If `TextEmbedding.list_supported_models()` lists the model, use it directly.
    - Otherwise, once per process and only when not yet registered, call `TextEmbedding.add_custom_model(model="intfloat/multilingual-e5-small", pooling=PoolingType.MEAN, normalization=True, sources=ModelSource(hf="intfloat/multilingual-e5-small"), dim=384, model_file="onnx/model.onnx")`.
    - Ticket 04's first task records the ONNX file's SHA-256 in its agent log.
  - **Loading:** with `cache_dir=paths.models_dir/fastembed` and `local_files_only=True`, except inside `fetch_model`.
  - **E5 prefixes:** M04 adds `query: ` or `passage: ` before embedding.
  - **Relevance scale.** `relevance` maps a cosine to 0..1 as `clamp((cosine − cosine_floor) / (1 − cosine_floor), 0, 1)`, because multilingual-e5 places even unrelated texts between about 0.7 and 1.0. Ticket 04's first task embeds 20 related and 20 unrelated multilingual pairs, records their cosines in its agent log, and sets the `cosine_floor` default to the highest unrelated cosine, rounded down to 0.05. `FakeEmbeddingEngine.relevance` returns the cosine clamped to 0..1.
  - **Plain calls.** M04 calls fastembed's plain `embed`, so no prefix is added twice.
  - **Languages:** the model is initialised from Multilingual-MiniLM and uses XLM-R's 100-language vocabulary. Ticket 04's first task records the model card's language list in its agent log; a search language outside it belongs in `build.topic_check_skip_languages` (risk R-20).
  - **Token counting:** `count_tokens` uses `tokenizers.Tokenizer.from_file(<model folder>/tokenizer.json)`.
  - **Download size:** about 470 MB.

## Interface

- **Folder:** `modules/M04_embedding_engine/`, package `m04_embeddings`
- **Depends On:** M02 (runtime libraries: fastembed, tokenizers).
- **Input Contract:** `embed(texts: Sequence[str], usage: Literal["query", "passage"]) -> EmbeddingBatch`; `count_tokens(text: str) -> int`; settings section `embeddings` (`EmbeddingsSettings`).
- **Output Contract:** - **Entry functions:**
    - `api.build_engine(context: RuntimeContext, model_id: str | None = None) -> EmbeddingEngine`: never downloads; raises `EmbeddingModelUnavailable` when the model is not on disk
    - `api.fetch_model(context: RuntimeContext, model_id: str | None = None) -> None`
  - **Protocol:** `EmbeddingEngine` with `@property model_id -> str`, `@property dimensions -> int`, `embed(texts: Sequence[str], usage: Literal["query", "passage"]) -> EmbeddingBatch`, `count_tokens(text: str) -> int` and `relevance(cosine: float) -> float`.
  - **Result:** `EmbeddingBatch(model_id: str, dimensions: int, vectors: tuple[tuple[float, ...], ...])`.
  - **Adapters:**
    - `FastEmbedEngine`
    - `FakeEmbeddingEngine`: each lower-cased word is hashed into one of 384 buckets and the vector is L2-normalised, so cosine similarity measures word overlap
  - **Commands:** `rag-forge-m04 fetch-model` and `self-test`.
  - **Settings model:** `EmbeddingsSettings`.
  - **Error:** `EmbeddingModelUnavailable(model_id: str)`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M04 ACCEPTANCE: PASS (9/9 checks)`.

- **Command:** run `run.bat m04 fetch-model` once (it needs internet), then `run.bat verify M04`.
- **Checks (9):**
  1. `[PASS] The model is stored in the app's .runtime\models folder`
  2. `[PASS] Each sentence becomes 384 numbers`
  3. `[PASS] "O gato dorme no sofá" is closer to "The cat sleeps on the couch" than to "Quarterly tax invoice"`
  4. `[PASS] "búsqueda híbrida" is closer to "hybrid search" than to "chocolate cake"`
  5. `[PASS] "ハイブリッド検索" (Japanese), "гибридный поиск" (Russian) and "हाइब्रिड खोज" (Hindi) are each closer to "hybrid search" than to "chocolate cake"`
  6. `[PASS] Works with internet access blocked (offline mode)`
  7. `[PASS] A model name that does not exist is refused with "embedding model not available"`
  8. `[PASS] All automated tests of this module passed`
  9. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M04 ACCEPTANCE: PASS (9/9 checks)`, then `RUNTIME LOG: <path>`.
- **Manual check:** switch off Wi-Fi and run `run.bat verify M04` again. It still ends with PASS.

## Definition of done

- [ ] First step: run `run.bat gate new-module M04 embedding_engine`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M04_embedding_engine/tests/acceptance.golden.txt`. `run.bat verify M04` refuses to run if that file changes.
- [ ] `run.bat gate check M04` ends with `GATE: PASS`.
- [ ] `run.bat verify M04` ends with `M04 ACCEPTANCE: PASS (9/9 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M04_embedding_engine/agent-logs/04-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M04`.

## Comments
