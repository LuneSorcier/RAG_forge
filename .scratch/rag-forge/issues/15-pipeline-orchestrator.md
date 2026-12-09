# 15: M15 Pipeline Orchestrator

Status: ready-for-agent
Blocked by: 01, 02, 03, 04, 05, 06, 07, 08, 09, 10, 11, 13, 14
Golden SHA-256: 1b9198de2b7e839d3abaffc8b54e7cee98b9ebf7802395559d7b254576746664

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M15 — Pipeline Orchestrator". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

The composition root. It wires the adapters and runs Full-Auto and Review-Plan builds one source at a time, with:
  - reserve backfill;
  - the topic check;
  - crash-safe resume;
  - cancellation;
  - typed progress events;
  - a demo kit.

  It also runs query, inspect, setup and doctor (with provisioning).

- **Rules:** 
  - **Per-source sequence:**
    1. Enter `StagingGuard.acquire(target)`.
    2. M13 extracts the leased file, using `engine.count_tokens`.
    3. Topic check: embed the plan's `canonical_title` plus `core_themes` (query, persisted in `AcquisitionPlan` so it works identically after pause or resume) and the first 3 chunks (passage). If `engine.relevance` of the cosine between the query vector and the mean passage vector is below `min_topic_similarity`, the source is rejected with `REJECTED_OFF_TOPIC`. For a source whose `PlannedSourceItem.language` is in `topic_check_skip_languages`, the check is skipped and logged as `topic_check_skipped`. Ticket 15's first task measures the relevance of the fixture pairs of checks 6 and 7 with the real model, records them in its agent log, and sets the `min_topic_similarity` default midway between the off-topic value and the lowest on-topic value.
    4. M14 commits the source or records its outcome, using the Source outcome mapping.
    5. Leave the guard; the raw file is deleted.
    6. Check `context.cancel`.
  - **Lease scope.** The lease covers steps 2-4. Resume starts from `committed_ids()` and `recorded_outcomes()`.
  - **Conversions:**
    - The brief's `query_sets` and `harvest.max_candidates_per_provider_language` become `HarvestQuery`, one `LanguageQueries` per `LocalizedQuerySet`.
    - `PlannedSourceItem` becomes `AcquisitionTarget`, with each `DownloadLink` becoming a `TargetLink`. Its `source_kind`, `language` and `language_from_record` become the `ExtractionRequest`'s `source_kind`, `language_hint` and `hint_from_record`, and `StagedArtifact.resolved_url` becomes its `source_url`.
    - `StagedArtifact`, `ExtractionOutcome` (including `linked_documents`) and plan metadata (including `language`) become `SourceCommitRecord`.
    - The other outcomes (including bibliographic fields and `language` from `PlannedSourceItem`) become `SourceOutcomeRecord`.
    - M11's `DestinationPolicy` carries M06's `user_agent` and, in demo builds, the demo file server's port.
  - **Status rules:**
    - `completed`: the build ended because the budget was met or no included item was left, and no source ended `failed`.
    - `partial_with_errors`: the same end, with at least one `failed` source.
    - `cancelled`: the cancel token was set.
    - `failed`: planning, harvest or ranking produced no plan, or `StagingDeleteFailed` or `BuildFolderBusy` stopped the build. `failure_message` says which.
    - `paused_for_review`: Review-Plan Mode is waiting for `ConfirmPlanCommand`.
  - **Existing packs.** A `BuildCommand` whose slug already has a pack is refused with "This pack already exists. Use resume to continue it." Demo builds use the slug `demo-<slug>` and replace any earlier demo pack with that name.
  - **Deferred sources.** A `ResumeCommand` running in `review_plan` mode (either saved on the pack or passed via `execution_mode="review_plan"`, including on a pack originally built in Full-Auto Mode) retries `deferred_human` sources and calls `OperatorPrompt`.
  - **Demo kit** (shipped in `src/m15_pipeline/demo/`, because `--demo` runs in the real app):
    - **Sources:** 6 packaged candidates, with budget 5 primary and 1 reserve. Item 4 is an HTML login page saved as `.pdf`, and item 6 is the reserve.
    - **Adapters:** `FakeLlmGateway` with JSON answers for M05's `BriefDraft` (call 1) and M10's `ScoreBatch` (one per shortlist batch), in that call order, which fix the ranking; and `FakeEmbeddingEngine`.
    - **Files:** a loopback file server started by M15, whose port goes into `DestinationPolicy`. When `ConfirmPlanCommand` or `ResumeCommand` runs on any `demo-` slug in a new process, M15 automatically re-attaches the demo kit (`FakeEmbeddingEngine`, a fresh loopback file server, and demo URLs re-bound to the active loopback port).
    - **`handoff` demo:** 2 sources, where source 2 is served through a demo `ExtendedAccessPort` that needs the operator.
  - **Provisioning and health checks.** `DoctorCommand(provision=True)` runs M04 `fetch_model` and M13 `fetch_ocr_models` for the writing systems of `brief.search_languages`. `DoctorCommand` checks `sqlite_fulltext` and `sqlite_vector` through M14's `check_sqlite_capabilities()`, `ai_service` (and `ConfigureLlmCommand`'s `ai_service_reachable`) through M03's `LlmGateway.ping()`, and OCR runtime libraries (`libGL` on Linux) through M13's `check_ocr_runtime()`. Each `DoctorCheck` reports OK or MISSING with a fix, for example "Linux: install libgl1". The `ocr_models` check uses `ocr_model_status` and lists the writing systems not installed and those with no model.
  - **LLM presets:**

  | Preset | Base URL | Model |
  |---|---|---|
  | `ollama_local` | `http://127.0.0.1:11434/v1` | `qwen2.5:14b` |
  | `openai` | `https://api.openai.com/v1` | entered by the operator |
  | `gemini` | `https://generativelanguage.googleapis.com/v1beta/openai/` | entered by the operator |
  | `openrouter` | `https://openrouter.ai/api/v1` | entered by the operator |
  | `custom` | entered by the operator | entered by the operator |

  `ConfigureLlmCommand` writes the M03 `llm` section and the secret through M02.

## Interface

- **Folder:** `modules/M15_pipeline_orchestrator/`, package `m15_pipeline`
- **Depends On:** M02, M03, M04, M05, M06, M07, M08, M09, M10, M11, M13, M14. M12 is wired later by ticket 19.
- **Input Contract:** 
  - **`PipelineCommand`,** a union discriminated by `kind`:
    - `BuildCommand(prompt, depth_profile: DepthProfileName?, execution_mode: ExecutionMode?, search_languages: tuple[LanguageCode, ...]?, demo: Literal["none", "standard", "handoff"] = "none")`
    - `ResumeCommand(topic_slug, execution_mode: ExecutionMode? = None)` (`None` reuses the pack's stored `execution_mode`; passing `"review_plan"` resumes a Full-Auto pack in Review-Plan Mode and retries `deferred_human` sources)
    - `ConfirmPlanCommand(topic_slug, excluded_numbers: tuple[int, ...])`
    - `QueryCommand(topic_slug, query_text, top_k: int?)`
    - `InspectCommand(topic_slug)`
    - `ListPacksCommand()`
    - `DoctorCommand(provision: bool)`
    - `BuildDefaultsCommand()`
    - `ConfigureLlmCommand(preset: Literal["ollama_local", "openai", "gemini", "openrouter", "custom"], base_url?, model?, api_key: SecretStr?)`
  - **Injected:** `EventSink` (`type EventSink = Callable[[PipelineEvent], None]`) and an `OperatorPrompt` Protocol: `ask(notice: OperatorNotice) -> OperatorDecision`.
    - `OperatorNotice(handoff_id, title, page_url, instruction, timeout_seconds: int)`
    - `OperatorDecision(action: Literal["done", "skip", "timed_out"])`
  - **Settings:** section `build`.
- **Output Contract:** 
  - **Entry function:** `api.run_command(context, command, sink, prompt) -> PipelineResult`.
  - **`PipelineEvent`,** a union discriminated by `kind`. Every event carries `run_id`, `job_id` and `staging_files_active: int`:
    - `StageChanged(stage: Literal["plan", "harvest", "rank", "review", "download", "extract", "store", "finish"])`
    - `SourceStarted(number: int, total: int, title)`
    - `SourceFinished(number: int, title, outcome: Literal["committed", "rejected", "skipped_unavailable", "deferred_human", "failed"], reason_code?)`
    - `ReviewReady(plan: ReviewPlanView)`
    - `HandoffRequested(notice: OperatorNotice)`
    - `HandoffDeferred(title)`
    - `WarningRaised(message)`: shown by M16 and M17, for example an extended endpoint's health warning (ticket 19)
    - `RunFinished(summary: BuildSummary)`
  - **Views:**
    - `ReviewPlanView(topic_slug, items: tuple[ReviewItem, ...])`, where `ReviewItem(number: int, title, role, included: bool, semantic_score: float)`
    - `PackSummaryView(topic_slug, canonical_title, source_count: int, chunk_count: int, embedding_model, execution_mode: ExecutionMode, sealed: bool)`
    - `SourceView(canonical_id, title, outcome, chunk_count: int)`
  - **`PipelineResult`,** one of:
    - `BuildSummary(run_id, job_id, topic_slug, status: Literal["completed", "paused_for_review", "partial_with_errors", "cancelled", "failed"], knowledge_pack_relpath, sources_planned, sources_committed, sources_rejected, sources_skipped_unavailable, sources_deferred_human, sources_failed, sources_skipped_already_committed, failure_message?, runtime_log_relpath)` (counts are `int`)
    - `QueryResult(topic_slug, retrieval_mode, hits: tuple[QueryHit(number: int, title, heading_path, page_start: int?, score: float, snippet), ...])`
    - `InspectResult(summary: PackSummaryView, sources: tuple[SourceView, ...])`
    - `ListPacksResult(packs: tuple[PackSummaryView, ...])`
    - `DoctorReport(checks: tuple[DoctorCheck(name: Literal["python_runtime", "sqlite_fulltext", "sqlite_vector", "embedding_model", "ocr_models", "ai_service", "staging_empty"], ok: bool, detail), ...])`
    - `SetupResult(saved: bool, ai_service_reachable: bool)`
    - `BuildDefaults(search_languages: tuple[LanguageCode, ...], depth_profile: DepthProfileName, execution_mode: ExecutionMode)`, read from M05's `BriefSettings` and M15's `build` section
  - **Settings model:** `BuildSettings`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M15 ACCEPTANCE: PASS (16/16 checks)`.

- **Command:** `run.bat verify M15`. It runs the demo kit, plus two checks with the real embedding model.
- **Checks (16):**
  1. `[PASS] Full-Auto demo build finished: 5 saved, 1 rejected (web login page), status completed`
  2. `[PASS] The reserve source replaced the rejected one`
  3. `[PASS] Review-Plan demo build paused with 6 sources; after unticking 2, only 4 were downloaded (3 saved, 1 rejected)`
  4. `[PASS] The build was stopped after 2 sources were saved; the resumed build skipped those 2, processed the remaining 4 (3 saved, 1 rejected), and saved no source twice`
  5. `[PASS] Cancelling during the 3rd source ended the build as cancelled, with 2 saved and no raw file left`
  6. `[PASS] With the real embedding model, a cooking text is rejected as off-topic and a RAG paper is accepted`
  7. `[PASS] With the real embedding model, a Japanese paper about retrieval-augmented generation is accepted for an English brief`
  8. `[PASS] Building a pack that already exists is refused with "This pack already exists. Use resume to continue it."`
  9. `[PASS] In the sign-in demo, Full-Auto defers the source that needs the operator and lists it at the end`
  10. `[PASS] In the sign-in demo with Review-Plan Mode, the operator prompt is shown, and after "done" the source is saved`
  11. `[PASS] The run log contains events from every step: plan, harvest, rank, download, extract, store`
  12. `[PASS] Searching the demo pack for "hybrid search" returns at least 1 result with title and page`
  13. `[PASS] The health check lists 7 requirements, each marked OK or MISSING`
  14. `[PASS] All automated tests of this module passed`
  15. `[PASS] The run log has entries from this module and does not contain the test key`
  16. `[PASS] The judge's own folder watcher saw at most 1 raw file, and 0 at the end`
- **Final line:** `M15 ACCEPTANCE: PASS (16/16 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M15 pipeline_orchestrator`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M15_pipeline_orchestrator/tests/acceptance.golden.txt`. `run.bat verify M15` refuses to run if that file changes.
- [ ] `run.bat gate check M15` ends with `GATE: PASS`.
- [ ] `run.bat verify M15` ends with `M15 ACCEPTANCE: PASS (16/16 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M15_pipeline_orchestrator/agent-logs/15-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M15`.

## Comments
