# 17: M17 Local Web UI

Status: ready-for-agent
Blocked by: 01, 02, 15
Golden SHA-256: 9c8849768875bed90b88d474b0df2e35e8641132aa5e69d715878e9a195410ea

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M17 — Local Web UI". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Serves a loopback-only FastAPI and zero-build static HTML/JS/CSS interface over M15 with live SSE progress, setup, Review-Plan toggling, resume, cancellation, Visible Browser Handoff and search.

- **Rules:** - **Port.** If 8765 is busy, the next `port_attempts` ports are tried, and the chosen address is printed.
  - **Per-launch token.** A random token is created at each launch. The browser is opened at `/?token=<token>`, and the page keeps it in `sessionStorage`. Every `POST` must carry header `X-RAG-Forge-Token`, and the SSE URL carries `token=`.
  - **Allowed hosts.** `TrustedHostMiddleware(allowed_hosts=["127.0.0.1", "localhost"])`.
  - **Builds.**
    - Each build runs in a worker thread with `context.for_job("build")`.
    - Events cross from the worker to the SSE endpoint through a `queue.Queue`, which the endpoint drains with `anyio.to_thread.run_sync`.
    - The worker catches every error in `jobs.py` and turns it into a `failed` status.
  - **Handoff.** The web `OperatorPrompt` waits for `POST /api/handoffs/{id}` until `timeout_seconds`.
  - **Routes.** Every route has an explicit `description=`.

## Interface

- **Folder:** `modules/M17_local_web_ui/`, package `m17_web_ui`
- **Depends On:** M02, M15 (runtime libraries: fastapi, uvicorn, sse-starlette, anyio).
- **Input Contract:** - **Payloads:**
    - `WebStartBuildPayload(prompt: str, depth_profile: DepthProfileName | None = None, execution_mode: ExecutionMode | None = None, search_languages: tuple[LanguageCode, ...] | None = None, demo: Literal["none", "standard", "handoff"] = "none")`. The build form shows the Search Languages as checkboxes, prefilled from `GET /api/build-defaults` (M15's `BuildDefaultsCommand`).
    - `WebResumeBuildPayload(execution_mode: ExecutionMode | None = None)`
    - `WebConfirmPlanPayload(excluded_numbers: tuple[int, ...] = ())`
    - `WebHandoffDecision(action: Literal["done", "skip"])`
    - `WebSetupPayload(preset: LlmPreset, base_url: str | None = None, model: str | None = None, api_key: SecretStr | None = None)`
    - `WebSearchPayload(topic_slug: str, query_text: str, top_k: int | None = None)`
  - **Routes:**
    - `GET /` (static files)
    - `GET /api/packs` (calls M15 `ListPacksCommand`, returns `ListPacksResult` JSON)
    - `GET /api/build-defaults` (calls M15 `BuildDefaultsCommand`, returns `BuildDefaults` JSON)
    - `POST /api/setup` (calls M15 `ConfigureLlmCommand`, returns `SetupResult` JSON)
    - `POST /api/builds` (starts M15 `BuildCommand`, returns `WebBuildJobResponse` JSON)
    - `POST /api/builds/{topic_slug}/resume` (starts M15 `ResumeCommand`, returns `WebBuildJobResponse` JSON)
    - `GET /api/builds/{job_id}/events` (SSE stream of `PipelineEvent` JSON)
    - `POST /api/builds/{job_id}/confirm` (runs M15 `ConfirmPlanCommand`, returns `WebBuildJobResponse` JSON)
    - `POST /api/builds/{job_id}/cancel` (cancels active `CancelToken`, returns `WebBuildJobResponse` JSON)
    - `POST /api/handoffs/{handoff_id}` (delivers `WebHandoffDecision` to awaiting `OperatorPrompt`)
    - `POST /api/search` (calls M15 `QueryCommand`, returns `QueryResult` JSON)
  - **Settings:** section `web_ui` (`WebUiSettings`).
- **Output Contract:** - **Entry functions:**
    - `api.create_app(context: RuntimeContext) -> FastAPI`
    - `api.main() -> None` serves both `rag-forge-web` and `rag-forge-m17`
  - **Build response:** `WebBuildJobResponse(job_id: str, topic_slug: str, events_url: str, status: Literal["running", "paused_for_review", "awaiting_handoff", "completed", "cancelled", "failed"])`.
  - **Events and results:** an SSE stream of `PipelineEvent` JSON, `ListPacksResult` JSON, and search results as `QueryResult` JSON.
  - **Settings model:** `WebUiSettings`.
  - **Conflicts:** HTTP 409 with `"A build is already running"` while a build runs.
  - **Keys:** never returned.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M17 ACCEPTANCE: PASS (12/12 checks)`.

- **Command:** `run.bat verify M17`.
- **Checks (12):**
  1. `[PASS] The web page opens only from this computer, not from the network`
  2. `[PASS] A demo build started from the web page showed progress for 6 sources and ended "completed"`
  3. `[PASS] Review-Plan: the plan was shown, 2 sources were unticked, and only 4 were downloaded`
  4. `[PASS] The Cancel button stopped a running demo build, which ended "cancelled"`
  5. `[PASS] A second build started while one is running is refused with "A build is already running"`
  6. `[PASS] In the sign-in demo, the web page showed the operator prompt, and clicking Done continued the build`
  7. `[PASS] A search for "hybrid search" returned at least 1 result with title and page`
  8. `[PASS] A request coming from another website was refused`
  9. `[PASS] The setup form saved the key and never sent it back`
  10. `[PASS] All automated tests of this module passed`
  11. `[PASS] The run log has entries from this module and does not contain the test key`
  12. `[PASS] The judge's own folder watcher saw at most 1 raw file, and 0 at the end`
- **Final line:** `M17 ACCEPTANCE: PASS (12/12 checks)`, then `RUNTIME LOG: <path>`.
- **Manual check:**
  1. Double-click `run.bat` (`run.command` on macOS). The browser opens at `http://127.0.0.1:8765` on the Setup page.
  2. Choose a hosted AI, paste the test key and click Save. "Saved" appears, and the key field shows dots.
  3. Type "Offline Hybrid RAG", pick Quick, choose Demo data and click Build. A progress bar moves, and "Raw files on disk" never shows more than 1.
  4. Tick "Review-Plan Mode" and click Build again. A checklist of 6 sources appears. Untick 2 and click Confirm. Only the 4 remaining sources are downloaded.
  5. Open the Search page and type "hybrid search". Numbered results show title and page.

## Definition of done

- [ ] First step: run `run.bat gate new-module M17 local_web_ui`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M17_local_web_ui/tests/acceptance.golden.txt`. `run.bat verify M17` refuses to run if that file changes.
- [ ] `run.bat gate check M17` ends with `GATE: PASS`.
- [ ] `run.bat verify M17` ends with `M17 ACCEPTANCE: PASS (12/12 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M17_local_web_ui/agent-logs/17-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M17`.

## Comments
