# 05: M05 Semantic Query Planner

Status: ready-for-agent
Blocked by: 01, 02, 03
Golden SHA-256: 1a8e1607714972bc7c39c9ae71c8e5dfc1d02ca24044d3f6085fa994d2632fcc

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M05 — Semantic Query Planner". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Turns the operator's prompt and Depth Profile into a validated Semantic Research Brief, and builds a fallback brief when the LLM is unavailable.

- **Rules:** 
  - **Slug and budgets.** `topic_slug = slugify(prompt_text)`. Budgets come from `DEPTH_BUDGETS`.
  - **Brief hash.** `brief_hash` is the SHA-256 hex of the brief as canonical JSON (sorted keys, no spaces), leaving out `brief_hash` and `planning_mode`.
  - **Repair.** When the LLM answer has an empty or duplicate query list, the planner asks once more. Lists still empty after that are filled from the fallback rules.
  - **Fallback:**
    - `canonical_title` is the trimmed prompt.
    - `core_themes` holds up to 5 distinct words of 4 or more letters from the prompt, after removing built-in English, Portuguese and Spanish stop words.
    - Academic queries are the prompt, the prompt + " survey" and the prompt + " review".
    - Book queries are the prompt, the prompt + " handbook" and the prompt + " introduction".
    - Web queries are the prompt, the prompt + " tutorial" and the prompt + " discussion".
    - The other lists are empty.

## Interface

- **Folder:** `modules/M05_semantic_query_planner/`, package `m05_query_planner`
- **Depends On:** M02, M03.
- **Input Contract:** `ResearchPromptInput(prompt_text: str, depth_profile: DepthProfileName, preferred_languages: tuple[str, ...]?)` (`None` means the `brief` setting); an injected `LlmGateway`.
- **Output Contract:** 
  - **Entry function:** `api.plan_brief(context, request, llm) -> SemanticResearchBrief`.
  - **Brief:** `SemanticResearchBrief(topic_slug, canonical_title, subject_domain, core_themes, sub_questions, academic_queries, book_queries, web_community_queries, inclusion_criteria, exclusion_criteria, preferred_languages, source_budget: int, reserve_budget: int, brief_hash, planning_mode: Literal["llm", "deterministic_fallback"])`.
  - **Error:** `EmptyPrompt`, with the message "Please type a research topic".

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M05 ACCEPTANCE: PASS (8/8 checks)`.

- **Command:** `run.bat verify M05`.
- **Checks (8):**
  1. `[PASS] Quick plans 15 sources plus 7 reserves`
  2. `[PASS] At least 3 academic, 3 book and 3 web searches, none empty, no duplicates`
  3. `[PASS] An AI answer with empty searches is repaired by asking once more`
  4. `[PASS] With the AI switched off, a basic plan is still made and labelled as a fallback plan`
  5. `[PASS] The same prompt and the same AI answers give the same plan fingerprint twice`
  6. `[PASS] An empty prompt is refused with "Please type a research topic"`
  7. `[PASS] All automated tests of this module passed`
  8. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M05 ACCEPTANCE: PASS (8/8 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M05 semantic_query_planner`.
- [ ] Before writing code, the check sentences above are committed, one per line in this order, as `modules/M05_semantic_query_planner/tests/acceptance.golden.txt`. `run.bat verify M05` refuses to run if that file changes.
- [ ] `run.bat gate check M05` ends with `GATE: PASS`.
- [ ] `run.bat verify M05` ends with `M05 ACCEPTANCE: PASS (8/8 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M05_semantic_query_planner/agent-logs/05-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M05`.

## Comments
