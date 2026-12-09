# 05: M05 Semantic Query Planner

Status: ready-for-agent
Blocked by: 01, 02, 03
Golden SHA-256: e7138067e16780832c4b9874862abe3ffbac44ac5242e8f35672444ceff00e82

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M05 — Semantic Query Planner". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Turns an operator prompt and Depth Profile into a validated, multilingual Semantic Research Brief with native-language queries per chosen Search Language and a deterministic fallback when the LLM is unavailable.

- **Rules:** - **Slug and budgets.** `topic_slug = slugify(prompt_text)`. Budgets come from `DEPTH_BUDGETS`.
  - **Prompt language.** The LLM reports it, and a code outside `SUPPORTED_LANGUAGES` is replaced by the fallback rule: `dominant_script(prompt_text)` gives the first language in `SUPPORTED_LANGUAGES` order written in that system (Cyrillic gives `ru`, Arabic `ar`, Devanagari `hi`), and Latin script or `None` gives `default_prompt_language`.
  - **Language choice.** The LLM orders `search_languages` by how likely the topic's literature exists in each language. M05 puts English and the prompt language first, then follows the LLM's order (unknown codes dropped, missing codes appended in setting order), and keeps the first `languages_per_profile[depth_profile]`. A `search_languages` list in the request replaces the setting, and its order is then the setting order; English and the prompt language are still put first.
  - **LLM calls.** Call 1 asks for a `BriefDraft`. It gives the prompt, the candidate languages, the number to keep and the always-kept codes, and asks for query sets for the languages the answer puts first. Call 2, made only when a chosen language's set is missing or invalid, asks for one `QueryRepair` covering all of them. No other call is made.
  - **Native queries.** For each chosen language, the LLM writes 3 academic, 3 book and 3 web queries in that language; extra queries are dropped. A set is invalid when a list has fewer than 3 distinct non-empty queries, or when the language's writing system is not Latin and no query contains a character whose `char_script` is that system (for Japanese, kana or han).
  - **Repair.** Invalid sets trigger one more request. A set still invalid after that is dropped and logged as `language_dropped`. If the prompt language's set is dropped, the fallback rules fill it. A dropped English set for a non-English prompt stays dropped.
  - **Brief hash.** `brief_hash` is the SHA-256 hex of the brief as canonical JSON (sorted keys, no spaces), leaving out `brief_hash` and `planning_mode`.
  - **Fallback** (the prompt language only, because there is nothing to translate with):
    - `canonical_title` is the trimmed prompt.
    - `core_themes` holds up to 5 distinct words of 4 or more letters from the prompt, longest first, so no stop-word list is needed. For a prompt in an unspaced script, the whole prompt is the one theme.
    - For an English prompt: academic queries are the prompt, the prompt + " survey" and the prompt + " review"; book queries are the prompt, the prompt + " handbook" and the prompt + " introduction"; web queries are the prompt, the prompt + " tutorial" and the prompt + " discussion".
    - For any other prompt language, each list holds the prompt alone.
    - The other lists are empty.

## Interface

- **Folder:** `modules/M05_semantic_query_planner/`, package `m05_query_planner`
- **Depends On:** M02, M03.
- **Input Contract:** `ResearchPromptInput(prompt_text: str, depth_profile: DepthProfileName, search_languages: tuple[LanguageCode, ...] | None = None)` (`None` means the `brief` setting); an injected `LlmGateway`; settings section `brief` (`BriefSettings`).
- **Output Contract:** - **Entry function:** `api.plan_brief(context: RuntimeContext, request: ResearchPromptInput, llm: LlmGateway) -> SemanticResearchBrief`.
  - **Brief:** `SemanticResearchBrief(topic_slug: str, canonical_title: str, subject_domain: str, prompt_language: LanguageCode, core_themes: tuple[str, ...], sub_questions: tuple[str, ...], query_sets: tuple[LocalizedQuerySet, ...], inclusion_criteria: tuple[str, ...], exclusion_criteria: tuple[str, ...], source_budget: int, reserve_budget: int, brief_hash: str, planning_mode: Literal["llm", "deterministic_fallback"])`.
  - **Query set:** `LocalizedQuerySet(language: LanguageCode, academic_queries: tuple[str, ...], book_queries: tuple[str, ...], web_queries: tuple[str, ...])`.
  - **LLM answer models** (public, so demo and test fixtures can be written):
    - `QuerySetDraft(language: str, academic_queries: tuple[str, ...], book_queries: tuple[str, ...], web_queries: tuple[str, ...])`
    - `BriefDraft(prompt_language: str, canonical_title: str, subject_domain: str, core_themes: tuple[str, ...], sub_questions: tuple[str, ...], inclusion_criteria: tuple[str, ...], exclusion_criteria: tuple[str, ...], language_order: tuple[str, ...], query_sets: tuple[QuerySetDraft, ...])`
    - `QueryRepair(query_sets: tuple[QuerySetDraft, ...])`
  - **Settings model:** `BriefSettings`.
  - **Error:** `EmptyPrompt(Exception)` with message `"Please type a research topic"`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M05 ACCEPTANCE: PASS (10/10 checks)`.

- **Command:** `run.bat verify M05`. It uses the fake AI.
- **Checks (10):**
  1. `[PASS] Quick plans 15 sources plus 7 reserves`
  2. `[PASS] A Standard plan for an English prompt searches in 12 languages, English first`
  3. `[PASS] Every chosen language has exactly 3 academic, 3 book and 3 web searches, none empty, no duplicates`
  4. `[PASS] An AI answer whose Japanese searches contain no Japanese characters is repaired by asking once more`
  5. `[PASS] A language whose searches are still wrong after the repair is dropped and logged, and the plan goes on`
  6. `[PASS] With the AI switched off, a prompt in Russian gets a basic plan with Russian searches, labelled as a fallback plan`
  7. `[PASS] The same prompt and the same AI answers give the same plan fingerprint twice`
  8. `[PASS] An empty prompt is refused with "Please type a research topic"`
  9. `[PASS] All automated tests of this module passed`
  10. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M05 ACCEPTANCE: PASS (10/10 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M05 semantic_query_planner`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M05_semantic_query_planner/tests/acceptance.golden.txt`. `run.bat verify M05` refuses to run if that file changes.
- [ ] `run.bat gate check M05` ends with `GATE: PASS`.
- [ ] `run.bat verify M05` ends with `M05 ACCEPTANCE: PASS (10/10 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M05_semantic_query_planner/agent-logs/05-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M05`.

## Comments
