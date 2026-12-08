# 06: M06 Harvest Core

Status: ready-for-agent
Blocked by: 01, 02
Golden SHA-256: eaa9636f61966ef1a81a00d8d583d88dc886dc4e360f7a1b7c656e14d79b5f40

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M06 — Harvest Core". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Defines the harvest provider seam and the Discovered Candidate contract. It runs providers one after another, so one provider's failure never affects another. It supplies one polite HTTP client: per-host spacing, `Retry-After`-aware retries, timeouts, a contact-email user agent, and fixture record/replay. The 12 provider adapters in M07-M09 plus the Unpaywall locator are the thirteen Primary Open Sources.

- **Rules:** 
  - **Requests:**
    - A request waits until `per_host_min_interval_seconds` has passed since the last request to that host.
    - A 429 or 503 response is retried up to `max_retries` times, waiting for `Retry-After`, capped at `retry_after_cap_seconds`.
    - A read timeout of `request_timeout_seconds` raises `ProviderTimeout` and is not retried.
  - **Isolation.** Any other exception from a provider is caught in `isolation.py` and becomes status `error`.
  - **Fixtures.**
    - **Location:** `<module>/tests/fixtures/<provider>/<first 16 hex of sha256(method, url, sorted params)>.json`.
    - **Content:** each file holds the status, headers and body.
    - **Modes:** in `replay` mode, a missing fixture raises `ProviderResponseInvalid`.
  - **Priority ranks:**

  | Rank | Provider |
  |---|---|
  | 1 | OpenAlex |
  | 2 | Crossref |
  | 3 | Semantic Scholar |
  | 4 | PubMed |
  | 5 | arXiv |
  | 6 | CORE |
  | 7 | DOAJ |
  | 8 | Open Library |
  | 9 | Internet Archive |
  | 10 | Stack Exchange |
  | 11 | Reddit |
  | 12 | Web General |

## Interface

- **Folder:** `modules/M06_harvest_core/`, package `m06_harvest_core`
- **Depends On:** M02 (runtime library: httpx).
- **Input Contract:** `HarvestQuery(topic_slug, academic_queries, book_queries, web_community_queries, max_candidates_per_provider: int)`; `providers: Sequence[HarvestProvider]`; `FixtureMode(kind: Literal["live", "record", "replay"], directory: Path?)`; settings section `harvest`.
- **Output Contract:** 
  - **Entry functions:**
    - `api.build_http_client(context, mode: FixtureMode) -> PoliteHttpClient`
    - `api.run_harvest(context, query, providers, http) -> HarvestBatch`
  - **HTTP client:** `PoliteHttpClient` with `get_json(url: str, params: Mapping[str, str], headers: Mapping[str, str]?) -> JsonValue` and `get_text(...) -> str`.
  - **Provider seam:**
    - `HarvestProvider` Protocol: `@property name`, `@property source_kinds -> tuple[SourceKind, ...]`, `@property priority_rank -> int`, `search(query, http) -> tuple[DiscoveredCandidate, ...]`
    - `OpenAccessLocator` Protocol: `locate(doi: str, http) -> tuple[str, ...]`
    - `DiscoveredCandidate(provider_name, provider_priority_rank: int, source_kind: SourceKind, title, authors, publication_year: int?, doi?, isbn?, arxiv_id?, landing_url, open_download_urls: tuple[str, ...], abstract_or_snippet, license_label?)`
  - **Results:**
    - `ProviderStatus(provider_name, status: Literal["ok", "rate_limited", "timeout", "error", "skipped_unconfigured"], candidate_count: int, message?)`
    - `HarvestBatch(topic_slug, candidates: tuple[DiscoveredCandidate, ...], provider_statuses: tuple[ProviderStatus, ...])`
  - **Exceptions that set a provider's status:** `ProviderNotConfigured`, `ProviderRateLimited`, `ProviderTimeout` and `ProviderResponseInvalid`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M06 ACCEPTANCE: PASS (9/9 checks)`.

- **Command:** `run.bat verify M06`. It runs three fake providers against a local test server, with the timeout set to 2 seconds for the test.
- **Checks (9):**
  1. `[PASS] Results from 2 healthy providers are kept when the third answers "429 Too Many Requests"`
  2. `[PASS] The busy provider was retried 3 times, waiting as long as the server asked`
  3. `[PASS] A provider that hangs is stopped after 2 seconds (test setting) and marked as timed out`
  4. `[PASS] A provider with no key is skipped as not configured, and the search continues`
  5. `[PASS] A provider that sends a damaged answer is marked as an error, and the others are kept`
  6. `[PASS] A replayed recording gives the same results as the live test server`
  7. `[PASS] No request left this computer`
  8. `[PASS] All automated tests of this module passed`
  9. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M06 ACCEPTANCE: PASS (9/9 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M06 harvest_core`.
- [ ] Before writing code, the check sentences above are committed, one per line in this order, as `modules/M06_harvest_core/tests/acceptance.golden.txt`. `run.bat verify M06` refuses to run if that file changes.
- [ ] `run.bat gate check M06` ends with `GATE: PASS`.
- [ ] `run.bat verify M06` ends with `M06 ACCEPTANCE: PASS (9/9 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M06_harvest_core/agent-logs/06-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M06`.

## Comments
