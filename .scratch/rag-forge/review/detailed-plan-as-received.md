## Detailed Implementation Plan

### Deliverable 1 — Complete Repository Folder Tree

```text
RAG_forge/
├── .gitignore
├── GLOSSARY.md
├── pyproject.toml
├── uv.lock
├── run.bat
├── run.sh
├── config/
│   ├── runtime_config.example.yaml
│   ├── extended_sources_config.example.yaml
│   ├── selectors.yaml
│   ├── runtime_config.yaml                  (git-ignored, created at first run)
│   ├── secrets.env                          (git-ignored, created at first run)
│   ├── extended_sources_config.yaml         (git-ignored, optional user file)
│   └── extended_sources_mirrors.txt         (git-ignored, optional user file)
├── docs/
│   └── adr/
│       ├── 0001-sqlite-fts5-vec-rapidocr-and-relative-runtime.md
│       ├── 0002-zero-comments-and-strict-module-isolation.md
│       ├── 0003-decoupled-user-configured-extended-access-plugin.md
│       └── 0004-fastapi-sse-local-ui-and-stdio-mcp-surface.md
├── .scratch/
│   └── rag-forge/
│       ├── spec.md
│       └── issues/
│           ├── 01-quality-gate-and-workspace-guard.md
│           ├── 02-runtime-config-and-observability.md
│           ├── 03-llm-and-embedding-engine.md
│           ├── 04-semantic-query-planner.md
│           ├── 05-primary-source-harvesters.md
│           ├── 06-dedup-and-acquisition-planner.md
│           ├── 07-extended-access-resolver.md
│           ├── 08-ephemeral-downloader-and-staging-guard.md
│           ├── 09-content-extractor-ocr-and-chunker.md
│           ├── 10-dual-knowledge-pack-store.md
│           ├── 11-stream-pipeline-orchestrator-and-cli.md
│           ├── 12-local-web-ui-and-bootstrappers.md
│           └── 13-local-mcp-query-server.md
├── app-runtime-logs/                        (git-ignored, root end-to-end JSONL logs)
├── .staging/                                (git-ignored, max 1 raw artifact at any instant)
├── .runtime/                                (git-ignored, uv/fastembed/rapidocr/playwright caches)
├── knowledge-bases/                         (git-ignored, relocatable Knowledge Packs)
│   └── <topic-slug>/
│       ├── index.sqlite
│       ├── chunks.jsonl
│       ├── source_provenance_manifest.json
│       ├── acquisition_plan.json
│       └── corpus/
│           └── <canonical-source-id>.md
└── modules/
    ├── M01_quality_gate_and_workspace_guard/
    │   ├── src/m01_quality_gate/
    │   ├── tests/
    │   └── agent-logs/
    ├── M02_runtime_config_and_observability/
    │   ├── src/m02_runtime_config/
    │   ├── tests/
    │   └── agent-logs/
    ├── M03_llm_and_embedding_engine/
    │   ├── src/m03_ai_engine/
    │   ├── tests/
    │   └── agent-logs/
    ├── M04_semantic_query_planner/
    │   ├── src/m04_query_planner/
    │   ├── tests/
    │   └── agent-logs/
    ├── M05_primary_source_harvesters/
    │   ├── src/m05_open_harvesters/
    │   ├── tests/
    │   └── agent-logs/
    ├── M06_dedup_and_acquisition_planner/
    │   ├── src/m06_acquisition_planner/
    │   ├── tests/
    │   └── agent-logs/
    ├── M07_extended_access_resolver/
    │   ├── src/resolvers/extended_access/
    │   ├── tests/
    │   └── agent-logs/
    ├── M08_ephemeral_downloader_and_staging_guard/
    │   ├── src/m08_ephemeral_downloader/
    │   ├── tests/
    │   └── agent-logs/
    ├── M09_content_extractor_ocr_and_chunker/
    │   ├── src/m09_content_extractor/
    │   ├── tests/
    │   └── agent-logs/
    ├── M10_dual_knowledge_pack_store/
    │   ├── src/m10_knowledge_store/
    │   ├── tests/
    │   └── agent-logs/
    ├── M11_stream_pipeline_orchestrator_and_cli/
    │   ├── src/m11_pipeline_cli/
    │   ├── tests/
    │   └── agent-logs/
    ├── M12_local_web_ui_and_bootstrappers/
    │   ├── src/m12_web_ui/
    │   ├── tests/
    │   └── agent-logs/
    └── M13_local_mcp_query_server/
        ├── src/m13_mcp_server/
        ├── tests/
        └── agent-logs/
```

### Deliverable 2 — Exact Linter & Zero-Comment Gate Configuration

#### A. Root `pyproject.toml` (Zero Comments, Strict Types, Strict Naming)

```toml
[project]
name = "rag-forge"
version = "0.1.0"
requires-python = ">=3.12,<3.13"

[tool.uv.workspace]
members = ["modules/*"]

[tool.ruff]
target-version = "py312"
line-length = 100
src = [
  "modules/M01_quality_gate_and_workspace_guard/src",
  "modules/M02_runtime_config_and_observability/src",
  "modules/M03_llm_and_embedding_engine/src",
  "modules/M04_semantic_query_planner/src",
  "modules/M05_primary_source_harvesters/src",
  "modules/M06_dedup_and_acquisition_planner/src",
  "modules/M07_extended_access_resolver/src",
  "modules/M08_ephemeral_downloader_and_staging_guard/src",
  "modules/M09_content_extractor_ocr_and_chunker/src",
  "modules/M10_dual_knowledge_pack_store/src",
  "modules/M11_stream_pipeline_orchestrator_and_cli/src",
  "modules/M12_local_web_ui_and_bootstrappers/src",
  "modules/M13_local_mcp_query_server/src",
]

[tool.ruff.lint]
select = [
  "E", "F", "W", "I", "N", "UP", "ANN", "B", "A", "C4", "DTZ", "ERA", "EXE", "FIX",
  "ICN", "LOG", "G", "PIE", "PT", "Q", "RSE", "RET", "SLF", "SIM", "TID", "TCH",
  "ARG", "PTH", "TD", "PGH", "PL", "TRY", "FLY", "PERF", "RUF",
]
ignore = ["D", "COM812", "ISC001"]

[tool.ruff.lint.flake8-tidy-imports]
ban-relative-imports = "all"

[tool.ruff.lint.pep8-naming]
classmethod-decorators = ["pydantic.field_validator", "pydantic.model_validator"]

[tool.pyright]
pythonVersion = "3.12"
typeCheckingMode = "strict"
reportMissingTypeStubs = "error"
reportUnknownMemberType = "error"
reportUnknownArgumentType = "error"
reportUnknownVariableType = "error"
reportUnnecessaryTypeIgnoreComment = "error"
reportPrivateUsage = "error"
include = ["modules"]

[tool.mypy]
python_version = "3.12"
strict = true
warn_unused_ignores = true
warn_redundant_casts = true
warn_unreachable = true
disallow_any_explicit = true
disallow_any_generics = true
disallow_untyped_defs = true
disallow_incomplete_defs = true
no_implicit_reexport = true
mypy_path = [
  "modules/M01_quality_gate_and_workspace_guard/src",
  "modules/M02_runtime_config_and_observability/src",
  "modules/M03_llm_and_embedding_engine/src",
  "modules/M04_semantic_query_planner/src",
  "modules/M05_primary_source_harvesters/src",
  "modules/M06_dedup_and_acquisition_planner/src",
  "modules/M07_extended_access_resolver/src",
  "modules/M08_ephemeral_downloader_and_staging_guard/src",
  "modules/M09_content_extractor_ocr_and_chunker/src",
  "modules/M10_dual_knowledge_pack_store/src",
  "modules/M11_stream_pipeline_orchestrator_and_cli/src",
  "modules/M12_local_web_ui_and_bootstrappers/src",
  "modules/M13_local_mcp_query_server/src",
]
```

#### B. Zero-Tolerance Comment, Docstring & Folder-Isolation Static Gate (M01 Rules)

1. **NO_PY_COMMENT** (`tokenize.COMMENT`): Tokenizes every `*.py` file under `modules/`. Fails immediately on any `tokenize.COMMENT` token, banning `#` comments, `# noqa`, `# type: ignore`, `# pragma: no cover`, `# ruff:`, and `.py` shebangs with zero exceptions.
2. **NO_PY_DOCSTRING** (`ast.Expr(ast.Constant(str))`): Parses every `*.py` file via `ast.parse()`. Fails on any standalone string literal expression anywhere in module, class, function, or statement bodies (banning docstrings and disguised triple-quoted prose).
3. **NO_CONFIG_OR_SCRIPT_COMMENT**:
   - `.yaml` / `.yml` / `.toml`: fails on any `#` token outside quoted string literals.
   - `.bat`: fails on any line beginning with `REM ` (case-insensitive) or `::`.
   - `.sh`: fails on any `#` outside quoted strings except exact line 1 `#!/usr/bin/env bash` in `run.sh`.
4. **MODULE_ISOLATION_GUARD**:
   - Verifies every directory under `modules/` matches `^M\d{2}_[a-z0-9_]+$` and contains `src/`, `tests/`, and `agent-logs/`.
   - Walks AST `Import` / `ImportFrom` in every module `MXX`: fails if `MXX` imports any module `MYY` with `YY >= XX`, imports any non-public internal submodule of `MYY`, or statically imports `resolvers.extended_access` anywhere outside M07 tests (M08 must load M07 dynamically via `importlib`).
5. **Unified Gate Invocation**: `uv run rag-forge-gate check` runs NO_PY_COMMENT + NO_PY_DOCSTRING + NO_CONFIG_OR_SCRIPT_COMMENT + MODULE_ISOLATION_GUARD + `ruff check .` + `pyright` + `mypy modules/` and exits 0 only if every check passes with zero violations.

### Deliverable 3 — Sequential Deep Module Specifications (M01–M13)

#### M01 — `modules/M01_quality_gate_and_workspace_guard/`

- **Single-Sentence Responsibility:** Enforces zero-comment, zero-docstring, strict static typing, and acyclic module folder-isolation invariants across the entire repository.
- **Strict Dependencies:** None
- **Input Contract:**

```python
class GateCheckRequest(BaseModel):
    repo_root: Path
    target_modules: tuple[str, ...]
    run_external_linters: bool
```

- **Output Contract:**

```python
class GateViolation(BaseModel):
    rule_id: Literal[
        "NO_PY_COMMENT",
        "NO_PY_DOCSTRING",
        "NO_CONFIG_OR_SCRIPT_COMMENT",
        "MODULE_ISOLATION_GUARD",
        "STATIC_IMPORT_FORBIDDEN",
        "RUFF_ERROR",
        "PYRIGHT_ERROR",
        "MYPY_ERROR",
    ]
    file_path: Path
    line_number: int
    column_number: int
    detail: str

class GateCheckReport(BaseModel):
    passed: bool
    scanned_files: int
    violations: tuple[GateViolation, ...]
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge-gate check --self-test`
  - Expected Observable Output: Exit code 0, JSON/table summary showing `passed: true`, `violations: 0`, plus self-test confirmation that injected temp fixtures with `# comment`, `"""docstring"""`, and a forbidden cross-module import each failed with the exact expected `rule_id`.

#### M02 — `modules/M02_runtime_config_and_observability/`

- **Single-Sentence Responsibility:** Resolves 100% relative portable runtime paths, validates typed configuration and Depth Profiles, redacts secrets, and provides structured JSONL Dual Logging for root runtime logs and per-module agent logs.
- **Strict Dependencies:** M01
- **Input Contract:**

```python
class RuntimeBootstrapRequest(BaseModel):
    repo_root: Path
    config_override_path: Path | None
    secrets_override_path: Path | None

class LogEventInput(BaseModel):
    stream: Literal["app_runtime", "module_agent"]
    module_id: str | None
    run_id: str
    level: Literal["INFO", "WARNING", "ERROR"]
    event_name: str
    payload: dict[str, str | int | float | bool | None]
```

- **Output Contract:**

```python
class DepthProfileName(StrEnum):
    QUICK = "quick"
    STANDARD = "standard"
    DEEP = "deep"
    MARIANA_DEEP = "mariana_deep"

class PerSourceLimits(BaseModel):
    max_download_bytes: int
    download_timeout_seconds: int
    extraction_timeout_seconds: int
    max_attempts: int

class PortablePaths(BaseModel):
    repo_root: Path
    runtime_dir: Path
    staging_dir: Path
    knowledge_bases_dir: Path
    app_runtime_logs_dir: Path
    config_dir: Path
    extended_sources_config: Path
    selectors_manifest: Path

class RuntimeConfig(BaseModel):
    paths: PortablePaths
    depth_budgets: dict[DepthProfileName, int]
    default_depth_profile: DepthProfileName
    default_mode: Literal["full_auto", "review_plan"]
    per_source_limits: PerSourceLimits
    llm_provider: Literal["openai_compatible", "ollama"]
    llm_base_url: str
    llm_model: str
    llm_api_key: SecretStr | None
    embedding_model: str
    embedding_dimensions: int
    extended_access_plugin_module: str
    extended_access_enabled: bool
    web_host: str
    web_port: int
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge-m02 verify-config --check-redaction`
  - Expected Observable Output: Exit code 0; prints resolved relative paths inside the active folder, confirms Quick=15 / Standard=40 / Deep=100 / Mariana Deep=250, writes one test JSONL event into `app-runtime-logs/`, and prints `SECRET_REDACTION=PASS` proving a dummy key never appears in the emitted log line.

#### M03 — `modules/M03_llm_and_embedding_engine/`

- **Single-Sentence Responsibility:** Provides swappable provider-agnostic LLM adapters (Gemini/OpenAI/OpenRouter/Ollama) with strict JSON schema coercion alongside local offline CPU ONNX embeddings via fastembed (`intfloat/multilingual-e5-small`).
- **Strict Dependencies:** M01, M02
- **Input Contract:**

```python
class StructuredCompletionRequest(BaseModel):
    system_prompt: str
    user_prompt: str
    json_schema: dict[str, object]
    temperature: float

class EmbeddingBatchRequest(BaseModel):
    texts: tuple[str, ...]
    usage: Literal["query", "passage"]
```

- **Output Contract:**

```python
class StructuredCompletionResult(BaseModel):
    raw_json: dict[str, object]
    provider: str
    model: str
    attempts_used: int

class EmbeddingBatchResult(BaseModel):
    model: str
    dimensions: int
    vectors: tuple[tuple[float, ...], ...]
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge-m03 self-test --offline`
  - Expected Observable Output: Exit code 0; verifies structured JSON coercion using the offline fake LLM adapter and executes local CPU fastembed (`intfloat/multilingual-e5-small`), printing `DIMENSIONS=384`, `MULTILINGUAL_SIMILARITY_PASS=true`, and confirming cache lives under `./.runtime/models/fastembed/`.

#### M04 — `modules/M04_semantic_query_planner/`

- **Single-Sentence Responsibility:** Interprets an operator's natural-language prompt and Depth Profile via M03 into a validated, multilingual SemanticResearchBrief with a canonical topic slug and source budget.
- **Strict Dependencies:** M01, M02, M03
- **Input Contract:**

```python
class ResearchPromptInput(BaseModel):
    prompt_text: str
    depth_profile: DepthProfileName
    preferred_languages: tuple[str, ...]
```

- **Output Contract:**

```python
class SemanticResearchBrief(BaseModel):
    topic_slug: str
    canonical_title: str
    subject_domain: str
    core_themes: tuple[str, ...]
    sub_questions: tuple[str, ...]
    academic_queries: tuple[str, ...]
    book_queries: tuple[str, ...]
    web_community_queries: tuple[str, ...]
    inclusion_criteria: tuple[str, ...]
    exclusion_criteria: tuple[str, ...]
    source_budget: int
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge-m04 plan --prompt "Sistemas híbridos de busca RAG offline" --depth quick --offline-fake`
  - Expected Observable Output: Exit code 0; outputs validated JSON showing filesystem-safe `topic_slug` (`sistemas-hibridos-de-busca-rag-offline`), `source_budget: 15`, and non-empty `academic_queries`, `book_queries`, and `web_community_queries`.

#### M05 — `modules/M05_primary_source_harvesters/`

- **Single-Sentence Responsibility:** Queries all thirteen prioritized Primary Open Sources (OpenAlex, Crossref, Semantic Scholar, Unpaywall, CORE, DOAJ, PubMed, arXiv, Open Library, Internet Archive, Stack Exchange, Reddit, Web General) and normalizes results into DiscoveredCandidate records with graceful per-provider degradation.
- **Strict Dependencies:** M01, M02, M04
- **Input Contract:**

```python
class HarvestRequest(BaseModel):
    brief: SemanticResearchBrief
    max_candidates_per_provider: int
    enabled_providers: tuple[str, ...]
```

- **Output Contract:**

```python
class ProviderStatus(BaseModel):
    provider_name: str
    status: Literal["ok", "rate_limited", "timeout", "error"]
    candidate_count: int
    message: str | None

class DiscoveredCandidate(BaseModel):
    provider_name: str
    provider_priority_rank: int
    source_kind: Literal["paper", "book", "qa_thread", "web_article"]
    title: str
    authors: tuple[str, ...]
    publication_year: int | None
    doi: str | None
    isbn: str | None
    arxiv_id: str | None
    landing_url: str
    open_download_urls: tuple[str, ...]
    abstract_or_snippet: str
    license_label: str | None

class HarvestBatch(BaseModel):
    topic_slug: str
    candidates: tuple[DiscoveredCandidate, ...]
    provider_statuses: tuple[ProviderStatus, ...]
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge-m05 harvest-fixtures`
  - Expected Observable Output: Exit code 0; replays recorded fixtures for all 13 providers plus 1 simulated HTTP 429 failure, printing `PROVIDERS_COVERED=13`, `GRACEFUL_DEGRADATION=PASS`, and the count of validated DiscoveredCandidate items.

#### M06 — `modules/M06_dedup_and_acquisition_planner/`

- **Single-Sentence Responsibility:** Collapses duplicate candidates by Canonical Source Identity, scores and ranks unique sources against the SemanticResearchBrief via M03, trims to the Depth Profile budget, and persists an editable AcquisitionPlan for Review-Plan Mode and resumability.
- **Strict Dependencies:** M01, M02, M03, M04, M05
- **Input Contract:**

```python
class AcquisitionPlanRequest(BaseModel):
    brief: SemanticResearchBrief
    harvest_batch: HarvestBatch
    excluded_canonical_ids: tuple[str, ...]
```

- **Output Contract:**

```python
class PlannedSourceItem(BaseModel):
    canonical_id: str
    rank: int
    included: bool
    source_kind: Literal["paper", "book", "qa_thread", "web_article"]
    title: str
    authors: tuple[str, ...]
    publication_year: int | None
    doi: str | None
    isbn: str | None
    arxiv_id: str | None
    primary_download_urls: tuple[str, ...]
    discovered_by_providers: tuple[str, ...]
    semantic_score: float
    relevance_rationale: str

class AcquisitionPlan(BaseModel):
    plan_version: str
    topic_slug: str
    depth_budget: int
    deduplicated_removed_count: int
    items: tuple[PlannedSourceItem, ...]
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge-m06 build-plan-fixture --exclude-index 2`
  - Expected Observable Output: Exit code 0; confirms duplicate DOI/ISBN candidates collapsed cleanly (`deduplicated_removed_count > 0`), item #2 persists with `included: false` across JSON save/reload, and active items respect `depth_budget`.

#### M07 — `modules/M07_extended_access_resolver/`

- **Single-Sentence Responsibility:** Provides a dynamically importlib-loaded, zero-hardcoded-domain web resolver (`src/resolvers/extended_access/`) that reads endpoints exclusively via `get_current_url(source_name)` and versioned `selectors.yaml`, runs startup health checks, automates configured portals with standard Playwright and polite 3–7s delays, and hands off interactive login or verification via Visible Browser Handoff.
- **Strict Dependencies:** M01, M02
- **Input Contract:**

```python
class ExtendedResolutionRequest(BaseModel):
    canonical_id: str
    adapter_name: Literal["academic_portal", "aggregated_library"]
    doi: str | None
    isbn: str | None
    title: str
    target_staging_file: Path
    allow_visible_handoff: bool
```

- **Output Contract:**

```python
class EndpointHealthReport(BaseModel):
    source_name: str
    configured_url: str | None
    active_url: str | None
    status: Literal["skipped_unconfigured", "healthy", "rotated_healthy", "degraded_unavailable"]
    http_status: int | None
    warning_message: str | None

class ExtendedResolutionResult(BaseModel):
    status: Literal["downloaded", "skipped_unconfigured", "unavailable", "handoff_timeout", "error"]
    used_url: str | None
    selector_version: str
    staged_file_path: Path | None
    required_human_handoff: bool
    detail: str
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge-m07 self-test-mock-portal`
  - Expected Observable Output: Exit code 0; spins up a local loopback mock HTTP server and proves: (1) empty config returns `skipped_unconfigured`, (2) HTTP 503 primary emits the warning referencing `extended_sources_config.yaml` and rotates to a mock fallback URL, (3) valid mock portal downloads using `selectors.yaml` (`version: "2024.01"`), and (4) simulated challenge DOM triggers the Visible Browser Handoff event.

#### M08 — `modules/M08_ephemeral_downloader_and_staging_guard/`

- **Single-Sentence Responsibility:** Guarantees peak single-file disk hygiene via an exclusive `./.staging/` lock, startup orphan sweep, bounded streaming HTTP downloads (1 GB / 30 min / 3 attempts), dynamic importlib fallback to M07, and a StagedArtifactLease context manager that unconditionally deletes raw files on exit.
- **Strict Dependencies:** M01, M02, M07 (loaded dynamically via importlib, zero static domain imports)
- **Input Contract:**

```python
class AcquisitionTarget(BaseModel):
    canonical_id: str
    source_kind: Literal["paper", "book", "qa_thread", "web_article"]
    title: str
    doi: str | None
    isbn: str | None
    primary_download_urls: tuple[str, ...]
```

- **Output Contract:**

```python
class StagedArtifactMetadata(BaseModel):
    canonical_id: str
    acquisition_channel: Literal["primary_open", "extended_access"]
    resolved_url: str
    staged_path: Path
    byte_size: int
    sha256_hex: str
    content_type_header: str | None
    attempts_used: int

class StagingAcquisitionOutcome(BaseModel):
    status: Literal["staged", "exceeded_byte_limit", "timed_out", "unavailable", "failed"]
    artifact: StagedArtifactMetadata | None
    failure_reason: str | None
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge-m08 self-test-hygiene`
  - Expected Observable Output: Exit code 0; plants a dummy orphan in `./.staging/`, downloads from a local loopback HTTP server, verifies `PEAK_STAGING_FILES=1`, triggers both a simulated consumer crash and a byte-limit overflow, and prints `FINAL_STAGING_FILES=0` and `ORPHAN_SWEEP=PASS`.

#### M09 — `modules/M09_content_extractor_ocr_and_chunker/`

- **Single-Sentence Responsibility:** Validates each staged raw file through a deterministic Physical and Content Integrity Gate under a 15-minute timeout, extracts structured Markdown with automatic `rapidocr-onnxruntime` OCR fallback on scanned PDFs, and produces heading-aware chunks with full provenance.
- **Strict Dependencies:** M01, M02, M08
- **Input Contract:**

```python
class ExtractionRequest(BaseModel):
    artifact: StagedArtifactMetadata
    expected_title: str
    topic_keywords: tuple[str, ...]
    max_chunk_tokens: int
    chunk_overlap_tokens: int
```

- **Output Contract:**

```python
class IntegrityVerdict(BaseModel):
    passed: bool
    verdict_code: Literal[
        "VALID_EMBEDDED_TEXT",
        "VALID_OCR_TEXT",
        "REJECTED_CORRUPT_MAGIC",
        "REJECTED_HTML_ERROR_PAGE",
        "REJECTED_EMPTY_OR_STUB",
        "REJECTED_EXTRACTION_TIMEOUT",
    ]
    detected_format: Literal["pdf", "epub", "html", "markdown", "text", "unknown"]
    page_count: int
    ocr_pages_count: int
    extracted_char_count: int

class ExtractedChunk(BaseModel):
    chunk_id: str
    canonical_id: str
    chunk_index: int
    heading_path: tuple[str, ...]
    page_start: int | None
    page_end: int | None
    token_estimate: int
    markdown_text: str

class ExtractionOutcome(BaseModel):
    canonical_id: str
    verdict: IntegrityVerdict
    full_markdown: str | None
    chunks: tuple[ExtractedChunk, ...]
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge-m09 self-test-fixtures`
  - Expected Observable Output: Exit code 0; processes 4 bundled fixtures and reports: clean PDF → `VALID_EMBEDDED_TEXT`, scanned image PDF → `VALID_OCR_TEXT` (via `rapidocr-onnxruntime`), fake HTML-as-PDF → `REJECTED_HTML_ERROR_PAGE`, corrupt bytes → `REJECTED_CORRUPT_MAGIC`.

#### M10 — `modules/M10_dual_knowledge_pack_store/`

- **Single-Sentence Responsibility:** Atomically commits extracted chunks, embeddings, structured Markdown files, `chunks.jsonl`, and `source_provenance_manifest.json` into a relocatable `knowledge-bases/<topic-slug>/` Knowledge Pack backed by SQLite (FTS5 + sqlite-vec), and serves Reciprocal Rank Fusion Hybrid Retrieval queries.
- **Strict Dependencies:** M01, M02, M03, M09
- **Input Contract:**

```python
class SourceCommitRecord(BaseModel):
    topic_slug: str
    source_item: PlannedSourceItem
    artifact_metadata: StagedArtifactMetadata
    extraction: ExtractionOutcome

class HybridQueryRequest(BaseModel):
    topic_slug: str
    query_text: str
    top_k: int
    keyword_weight: float
    vector_weight: float
```

- **Output Contract:**

```python
class CommitReceipt(BaseModel):
    canonical_id: str
    committed_chunk_count: int
    markdown_relpath: str
    sqlite_rowid_range: tuple[int, int]
    manifest_updated: bool

class HybridSearchHit(BaseModel):
    chunk_id: str
    canonical_id: str
    source_title: str
    heading_path: tuple[str, ...]
    page_start: int | None
    rrf_score: float
    bm25_rank: int | None
    vector_rank: int | None
    snippet: str

class HybridQueryResponse(BaseModel):
    topic_slug: str
    embedding_model: str
    hits: tuple[HybridSearchHit, ...]
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge-m10 self-test-pack`
  - Expected Observable Output: Exit code 0; commits fixture chunks into a temporary pack, moves the pack directory to a second path, runs a hybrid query returning top-ranked hits with citations, verifies `index.sqlite`, `chunks.jsonl`, `corpus/*.md`, and `source_provenance_manifest.json`, and confirms simulated crash rollback leaves zero partial rows.

#### M11 — `modules/M11_stream_pipeline_orchestrator_and_cli/`

- **Single-Sentence Responsibility:** Orchestrates Full-Auto and Review-Plan builds, crash-safe resume, startup M07 health checks, strict one-source-at-a-time streaming (M08 → M09 → M10 → unlink), root `app-runtime-logs/` telemetry, and the headless `rag-forge` CLI.
- **Strict Dependencies:** M01, M02, M03, M04, M05, M06, M07, M08, M09, M10
- **Input Contract:**

```python
class PipelineRunCommand(BaseModel):
    action: Literal["build", "resume", "query", "inspect", "doctor", "init"]
    prompt: str | None
    topic_slug: str | None
    depth_profile: DepthProfileName
    execution_mode: Literal["full_auto", "review_plan"]
    query_text: str | None
    top_k: int
```

- **Output Contract:**

```python
class PipelineRunSummary(BaseModel):
    run_id: str
    topic_slug: str
    status: Literal["completed", "paused_for_review", "partial_with_errors", "failed"]
    knowledge_pack_relpath: str
    sources_planned: int
    sources_committed: int
    sources_rejected: int
    sources_skipped_already_committed: int
    peak_staging_file_count: int
    final_staging_file_count: int
    runtime_log_relpath: str
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge build --prompt "Offline Hybrid RAG" --depth quick --offline-demo`
  - Expected Observable Output: Exit code 0; prints live per-source stream progress, ends with `status: completed`, `peak_staging_file_count: 1`, `final_staging_file_count: 0`, writes an end-to-end JSONL log under `app-runtime-logs/`, and `uv run rag-forge query offline-hybrid-rag "hybrid search"` returns ranked citations.

#### M12 — `modules/M12_local_web_ui_and_bootstrappers/`

- **Single-Sentence Responsibility:** Serves the zero-build FastAPI + static HTML/JS local Web UI with live SSE streaming, guided first-run config wizard, Review-Plan checklist, Visible Browser Handoff prompt, and query playground, packaged with self-bootstrapping `run.bat` and `run.sh` launchers.
- **Strict Dependencies:** M01, M02, M11
- **Input Contract:**

```python
class WebStartBuildPayload(BaseModel):
    prompt: str
    depth_profile: DepthProfileName
    execution_mode: Literal["full_auto", "review_plan"]

class WebConfirmPlanPayload(BaseModel):
    topic_slug: str
    included_canonical_ids: tuple[str, ...]
```

- **Output Contract:**

```python
class WebBuildJobResponse(BaseModel):
    run_id: str
    topic_slug: str
    sse_stream_url: str
    status: Literal["running", "awaiting_review", "awaiting_handoff", "completed", "failed"]

class SseProgressEvent(BaseModel):
    event_type: Literal["stage_update", "source_progress", "review_ready", "handoff_required", "completed", "error"]
    run_id: str
    staging_files_active: int
    completed_sources: int
    total_sources: int
    message: str
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge-m12 self-test-ui` (or double-click `run.bat` on Windows / `./run.sh` on macOS/Linux)
  - Expected Observable Output: Exit code 0; automated test boots FastAPI on an ephemeral loopback port, submits an offline demo build, receives SSE `source_progress` and `completed` events with `staging_files_active <= 1`, and receives HTTP 200 search hits from the query endpoint. Double-clicking `run.bat` / `./run.sh` auto-bootstraps uv + dependencies and opens `http://127.0.0.1:8765` automatically.

#### M13 — `modules/M13_local_mcp_query_server/`

- **Single-Sentence Responsibility:** Exposes a standalone read-only local stdio MCP Server over M10 so local AI clients (Claude Desktop, Cursor, Antigravity) can list, hybrid-search, read Markdown sources, and inspect Provenance Manifests across all local Knowledge Packs.
- **Strict Dependencies:** M01, M02, M03, M10
- **Input Contract:**

```python
class McpSearchPackArgs(BaseModel):
    topic_slug: str
    query: str
    top_k: int

class McpGetSourceArgs(BaseModel):
    topic_slug: str
    canonical_id: str
```

- **Output Contract:**

```python
class McpKnowledgePackEntry(BaseModel):
    topic_slug: str
    source_count: int
    chunk_count: int
    embedding_model: str

class McpToolResult(BaseModel):
    ok: bool
    tool_name: Literal[
        "list_knowledge_packs",
        "search_knowledge_pack",
        "get_source_document",
        "get_provenance_manifest",
    ]
    data: dict[str, object]
    error_message: str | None
```

- **Non-Coder Acceptance Test:**
  - Command: `uv run rag-forge-mcp --self-test-stdio`
  - Expected Observable Output: Exit code 0; spawns the stdio server over pipes, completes MCP initialize + tools/list (confirming all 4 tools), executes `search_knowledge_pack` against a fixture pack, rejects a `../` traversal slug cleanly, and prints `MCP_STDIO_SELF_TEST=PASS`.
