# 09: M09 Community and Web Harvesters

Status: ready-for-agent
Blocked by: 01, 02, 06
Golden SHA-256: 2fb115a511de7ad0bdfb32c015308aa79aa83f7701e26f8050be0e107a8ec7c4

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M09 — Community and Web Harvesters". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

**Scope note:** Free services only (risk R-11, decided by the owner on 2026-12-08). `ddgs` is kept and on by default (risk R-23, decided by the owner on 2026-12-08, a named exception to the fingerprint-evasion ban). Before pinning, re-check the free tiers, the `ddgs` licence, its README disclaimer and its `primp` dependency, and record the result in the agent log.

## What to build

Provides `HarvestProvider` adapters for Stack Exchange, Reddit, Wikipedia and an ordered free-tier `WebSearchBackend` chain (`tavily`, `exa`, `searxng`, `ddgs`) with quota fallback.

- **Rules:** - **Stack Exchange** searches each site in `stack_exchange_sites`. When Portuguese, Russian, Spanish or Japanese is chosen, it also searches `pt.stackoverflow`, `ru.stackoverflow`, `es.stackoverflow` or `ja.stackoverflow` with that language's queries. Source kind `web_community`. It sends the key named by `stack_exchange_key_secret` via `PoliteHttpClient`'s `secret_params` (`key`) when one is set so it never enters recordings or logs (the API allows 300 requests a day per address without a key and 10,000 with one), honours the API's `backoff` field, and stops for the run when `quota_remaining` reaches 0.
  - **Reddit** obtains an OAuth2 bearer token via `PoliteHttpClient.post_form` (`grant_type=client_credentials` with HTTP Basic auth from `reddit_client_id_secret` and `reddit_client_secret_secret`). Source kind `web_community`.
  - **Wikipedia** (when `wikipedia_enabled`):
    - For each chosen language, it calls the MediaWiki search API of that language's edition (`<code>.wikipedia.org`).
    - Each hit's `landing_url` is `https://<code>.wikipedia.org/wiki/<title>`, and its download link is the page's HTML from the edition's REST API (`/api/rest_v1/page/html/<title>`), with spaces in the title written as `_` and the title percent-encoded (`/` as `%2F`). Source kind `web_page`, licence `CC BY-SA 4.0`.
    - Requests use M06's `user_agent`, and M15 gives M11 the same string for downloads, as the Wikimedia user-agent policy asks. A 403 answer becomes status `error` with "Wikipedia asks for a contact email: set harvest.contact_email".
  - **Web Search:**
    - **Queries.** For each chosen language, each web query is sent. When `document_query_variants` is on, the first academic query plus ` filetype:pdf` is sent first, only to backends whose `supports_operators` is true (SearXNG and ddgs).
    - **Backend chain.** A query goes to the first backend in `providers.web.backends` that is configured and not exhausted. Tavily needs its key (sent as `Authorization: Bearer`), Exa needs its key (sent as `x-api-key`), SearXNG needs `searxng_url` (with JSON output enabled on that server), and ddgs needs nothing.
    - **Quota fallback.** A `ProviderHttpError` with status 402, 432 or 433, a `ProviderRateLimited`, or ddgs's `RatelimitException` raises `BackendQuotaExhausted`: the backend is skipped for the rest of the run, and the same query goes to the next backend. Status 401 or 403 also skips the backend for the run, logged as `backend_key_rejected`. A timeout, or ddgs's `TimeoutException` or `DDGSException`, sends only that query to the next backend.
    - **Status.** With no backend configured, Web Search reports `skipped_unconfigured`. When every configured backend is exhausted, it reports `rate_limited`.
    - **Candidates.** Each `WebResult` becomes a `DiscoveredCandidate` with source kind `web_page`. Its `landing_url` and its only `open_download_urls` entry are both the result URL, and its `language` is the query's language.
    - **Language.** Tavily and Exa receive the query text only. SearXNG receives `language=<code>`. ddgs receives a `region` from a fixed table in M09 (for example `ja` becomes `jp-jp` and `pt` becomes `br-pt`; a language with no region uses `wt-wt`).
    - **Requests.** Tavily and Exa use M06's `post_json`, and SearXNG uses `get_json`. ddgs makes its own HTTP calls, so `DdgsBackend` wraps the library behind a private `DdgsClient` Protocol whose fake replays recorded result lists, and it spaces its calls by `harvest.per_host_min_interval_seconds` itself. ddgs result fields map `href` to `url`, `title` to `title` and `body` to `snippet`.
    - **Free tiers checked on 2026-12-08** (ticket 09 re-checks them): Tavily 1,000 credits a month without a card; Exa about $10 of free credit without a card (Exa's own page described it as monthly; ticket 09 confirms whether it is monthly or one-time); SearXNG self-hosted; ddgs keyless (on by default; R-23). Not shipped: Bing Web Search API (retired on 11 August 2025), Perplexity API (no free tier), Brave Search API (card required, metered billing), Google Custom Search JSON API (closed to new customers).

## Interface

- **Folder:** `modules/M09_community_web_harvesters/`, package `m09_community_web`
- **Depends On:** M02, M06 (runtime library: ddgs).
- **Input Contract:** settings sections `providers.community` (`CommunityProviderSettings`), `providers.web` (`WebProviderSettings`) and `harvest` (`HarvestSettings`); `HarvestQuery`.
- **Output Contract:** - **Entry function:** `api.community_web_providers(context: RuntimeContext) -> tuple[HarvestProvider, ...]`.
  - **Backend seam:**
    - `WebSearchBackend` Protocol: `@property name -> str`, `@property supports_operators -> bool`, `search(query: str, language: LanguageCode, max_results: int, http: PoliteHttpClient) -> tuple[WebResult, ...]`
    - `WebResult(url: str, title: str, snippet: str)`
    - adapters `TavilyBackend`, `ExaBackend`, `SearxngBackend`, `DdgsBackend` and `FakeWebSearchBackend`
    - error `BackendQuotaExhausted(backend_name: str)`
  - **Commands:** `rag-forge-m09 record-fixtures` and `self-test`.
  - **Settings models:** `CommunityProviderSettings` and `WebProviderSettings`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M09 ACCEPTANCE: PASS (12/12 checks)`.

- **Command:** `run.bat verify M09`. It replays committed recordings.
- **Checks (12):**
  1. `[PASS] Stack Exchange: 10 of 10 recorded answers read correctly`
  2. `[PASS] A Portuguese search also asks Stack Overflow in Portuguese (pt.stackoverflow)`
  3. `[PASS] Reddit with test credentials: 5 of 5 recorded threads read correctly`
  4. `[PASS] Reddit without credentials is skipped as not configured`
  5. `[PASS] Wikipedia: 5 of 5 recorded Japanese results come from the Japanese edition, each with a page link and the CC BY-SA licence`
  6. `[PASS] With the default settings and no key set, Web Search uses the free ddgs search: 10 of 10 recorded results read as web pages`
  7. `[PASS] When the first search service says its free quota is used up, the next one answers the same search, and the first is not asked again`
  8. `[PASS] The document search ("filetype:pdf") goes only to services that understand it, and a PDF result keeps its file link`
  9. `[PASS] With every search service removed from the settings, Web Search is skipped as not configured`
  10. `[PASS] The test search keys appear in no recording and no log line`
  11. `[PASS] All automated tests of this module passed`
  12. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M09 ACCEPTANCE: PASS (12/12 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M09 community_web_harvesters`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M09_community_web_harvesters/tests/acceptance.golden.txt`. `run.bat verify M09` refuses to run if that file changes.
- [ ] `run.bat gate check M09` ends with `GATE: PASS`.
- [ ] `run.bat verify M09` ends with `M09 ACCEPTANCE: PASS (12/12 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M09_community_web_harvesters/agent-logs/09-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M09`.

## Comments
