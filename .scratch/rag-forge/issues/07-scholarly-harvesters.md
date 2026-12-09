# 07: M07 Scholarly Harvesters

Status: ready-for-agent
Blocked by: 01, 02, 06
Golden SHA-256: ca8d10e278b54ab7cc9f138fe7d1ba4a2f80573dd73e4d1314fe604f22539b8b

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M07 — Scholarly Harvesters". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Provides `HarvestProvider` adapters for OpenAlex, Crossref, Semantic Scholar, PubMed, arXiv, CORE and DOAJ plus the Unpaywall `OpenAccessLocator`.

- **Rules:** - **Configuration.** Unpaywall and the OpenAlex polite pool need `harvest.contact_email`. CORE needs its key. Each one is skipped as not configured without it.
  - **Untrusted text.** Abstracts and snippets are stored as plain text and never sent to the LLM as instructions (M10 fences them).
  - **Languages.** As in M06's provider-language table. M07 holds the fixed table from the 33 codes to PubMed's English language names (falling back to the prompt language's academic queries if `HarvestQuery` has no English query set), and ticket 07's first task records the language codes OpenAlex actually emits.

## Interface

- **Folder:** `modules/M07_scholarly_harvesters/`, package `m07_scholarly`
- **Depends On:** M02, M06.
- **Input Contract:** settings sections `providers.scholarly` (`ScholarlyProviderSettings`) and `harvest` (`HarvestSettings`, for `contact_email`); `HarvestQuery`.
- **Output Contract:** - **Entry functions:**
    - `api.scholarly_providers(context: RuntimeContext) -> tuple[HarvestProvider, ...]`
    - `api.unpaywall_locator(context: RuntimeContext) -> OpenAccessLocator`
  - **Commands:** `rag-forge-m07 record-fixtures` (a maintainer step that needs internet and keys) and `self-test`.
  - **Settings model:** `ScholarlyProviderSettings`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M07 ACCEPTANCE: PASS (12/12 checks)`.

- **Command:** `run.bat verify M07`. It replays committed recordings.
- **Checks (12):**
  1. `[PASS] OpenAlex: 10 of 10 recorded results read correctly`
  2. `[PASS] Crossref: 10 of 10 recorded results read correctly`
  3. `[PASS] Semantic Scholar: 10 of 10 recorded results read correctly`
  4. `[PASS] PubMed: 10 of 10 recorded results read correctly`
  5. `[PASS] arXiv: 10 of 10 recorded results read correctly`
  6. `[PASS] CORE (with a test key): 10 of 10 recorded results read correctly`
  7. `[PASS] DOAJ: 10 of 10 recorded results read correctly`
  8. `[PASS] The open-access lookup (Unpaywall) found 1 open PDF link for a recorded PLOS ONE article`
  9. `[PASS] CORE without a key is skipped as not configured; the other 6 sources still return results`
  10. `[PASS] An OpenAlex search in Japanese asks only for Japanese-language works, and its results are labelled Japanese`
  11. `[PASS] All automated tests of this module passed`
  12. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M07 ACCEPTANCE: PASS (12/12 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M07 scholarly_harvesters`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M07_scholarly_harvesters/tests/acceptance.golden.txt`. `run.bat verify M07` refuses to run if that file changes.
- [ ] `run.bat gate check M07` ends with `GATE: PASS`.
- [ ] `run.bat verify M07` ends with `M07 ACCEPTANCE: PASS (12/12 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M07_scholarly_harvesters/agent-logs/07-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M07`.

## Comments
