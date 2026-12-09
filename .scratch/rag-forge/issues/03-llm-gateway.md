# 03: M03 LLM Gateway

Status: ready-for-agent
Blocked by: 01, 02
Golden SHA-256: 3d47373d0ba63a547d67469f15a9663fc659616d3c8fe96308623b71dfb0e1b5

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M03 — LLM Gateway". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Returns validated, typed structured answers with centralized retries and reachability checks from any OpenAI-compatible LLM endpoint (Ollama `/v1`, OpenAI, Gemini, or OpenRouter).

- **Rules:** 1. The response model's JSON schema is appended to the system prompt.
  2. The reply is parsed with `model_validate_json` after removing a surrounding code fence.
  3. Each failure (bad JSON or failed validation) counts one attempt, up to `llm.max_attempts`.
  4. The API key comes from `context.secret(llm.api_key_secret)`. A missing key is allowed, for Ollama.
  5. `ping()` checks reachability of `llm.base_url` (models list) with a short timeout (at most 5 seconds), returning `True` on a 2xx answer and `False` on connection, timeout or auth failure, without logging the API key.

## Interface

- **Folder:** `modules/M03_llm_gateway/`, package `m03_llm_gateway`
- **Depends On:** M02 (runtime library: openai).
- **Input Contract:** - `CompletionRequest(system_prompt: str, user_prompt: str, temperature: float = 0.0)`
  - settings section `llm` (`LlmSettings`)
- **Output Contract:** - **Entry function:** `api.build_gateway(context: RuntimeContext) -> LlmGateway`.
  - **Protocol:** `LlmGateway` with `complete[T: BaseModel](request: CompletionRequest, response_model: type[T]) -> CompletionResult[T]` and `ping() -> bool`.
  - **Result:** `CompletionResult[T: BaseModel](value: T, model: str, attempts_used: int)`.
  - **Adapters:** `OpenAiCompatibleGateway` and `FakeLlmGateway(answers: tuple[str, ...])`.
  - **Commands:** `rag-forge-m03 ping` (opt-in live reachability check; prints `PASS` or `DEGRADED`) and `self-test`.
  - **Settings model:** `LlmSettings`.
  - **Errors:** `LlmUnavailable(message: str)` and `LlmInvalidOutput(message: str, attempts_used: int)`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M03 ACCEPTANCE: PASS (7/7 checks)`.

- **Command:** `run.bat verify M03`. It uses a local fake OpenAI-compatible server, with no internet.
- **Checks (7):**
  1. `[PASS] A valid answer comes back as typed data in 1 attempt`
  2. `[PASS] An invalid answer is retried and accepted on attempt 2`
  3. `[PASS] Three invalid answers stop with "AI service returned invalid output after 3 attempts"`
  4. `[PASS] An unreachable AI service is given up within 5 seconds with "AI service not reachable"`
  5. `[PASS] The API key appears in no log line and no error message`
  6. `[PASS] All automated tests of this module passed`
  7. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M03 ACCEPTANCE: PASS (7/7 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M03 llm_gateway`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M03_llm_gateway/tests/acceptance.golden.txt`. `run.bat verify M03` refuses to run if that file changes.
- [ ] `run.bat gate check M03` ends with `GATE: PASS`.
- [ ] `run.bat verify M03` ends with `M03 ACCEPTANCE: PASS (7/7 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M03_llm_gateway/agent-logs/03-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M03`.

## Comments
