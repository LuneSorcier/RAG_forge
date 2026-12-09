# 06: M06 Harvest Core

Status: ready-for-agent
Blocked by: 01, 02
Golden SHA-256: 529ef1ecd6145f312f5fa610e44b44feda60a3bc097711e52b6fdc4172b110a8

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M06 — Harvest Core". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Defines the harvest provider seam, Discovered Candidate contract, failure-isolated sequential runner, and polite record/replay HTTP client shared by all fourteen Primary Open Sources.

- **Rules:** - **Requests:**
    - A request waits until `per_host_min_interval_seconds` has passed since the last request to that host.
    - A 429 or 503 response is retried up to `max_retries` times, waiting for `Retry-After`, capped at `retry_after_cap_seconds`.
    - A read timeout of `request_timeout_seconds` raises `ProviderTimeout` and is not retried.
  - **Isolation.** Any other exception from a provider is caught in `isolation.py` and becomes status `error`.
  - **Languages.** `run_harvest` passes a provider only the `LanguageQueries` of languages in its `supported_languages`. A provider applies its API's language filter where one exists and sets each candidate's `language` from the API's record, else from the query's language. It returns at most `max_candidates_per_provider_language` candidates per language, taken round-robin across that language's queries in list order. A record language outside `SUPPORTED_LANGUAGES` gives `language = None`; a missing record language gives the query's language with `language_from_record = false`.
  - **Fixtures.**
    - **Location:** `<module>/tests/fixtures/<provider>/<first 16 hex of sha256("<METHOD>\n<url>\n" + canonical JSON of the sorted params or of the POST body)>.json`.
    - **Content:** each file holds the response status, headers and body. Request headers are never stored. API keys travel in request headers whenever the API supports it; for APIs that accept a key only as a query parameter (such as Stack Exchange), callers pass it via `secret_params`, which is sent on the live wire but excluded from fixture hash keys, recordings, error messages and logs.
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
  | 12 | Wikipedia |
  | 13 | Web Search |

  - **Provider languages:**

  | Provider | Query list | `supported_languages` | Language filter |
  |---|---|---|---|
  | OpenAlex | academic | all | `language:<code>` for the codes OpenAlex emits (ticket 07 lists them with `group_by=language`); no filter otherwise |
  | Crossref, Semantic Scholar, CORE, DOAJ | academic | all | none |
  | PubMed | the English academic queries, once per chosen language (or the prompt language's academic queries when `HarvestQuery` has no English query set) | all | `<English language name>[la]` from a fixed table in M07 (for example `japanese[la]`); none for English |
  | arXiv | academic | en | none |
  | Open Library | book | all | `language:<MARC 21 code>` |
  | Internet Archive | book | all | `language:(<MARC 21 code> OR <English language name>)` |
  | Stack Exchange | web | en for `stack_exchange_sites`; pt, ru, es and ja for the localized sites | the site |
  | Reddit | web | all | none |
  | Wikipedia | academic | all | the language edition |
  | Web Search | web, plus one document query built from academic | all | per backend (M09) |

## Interface

- **Folder:** `modules/M06_harvest_core/`, package `m06_harvest_core`
- **Depends On:** M02 (runtime library: httpx).
- **Input Contract:** `HarvestQuery(topic_slug: str, language_queries: tuple[LanguageQueries, ...], max_candidates_per_provider_language: int)`, where `LanguageQueries(language: LanguageCode, academic_queries: tuple[str, ...], book_queries: tuple[str, ...], web_queries: tuple[str, ...])`; `providers: Sequence[HarvestProvider]`; `FixtureMode(kind: Literal["live", "record", "replay"], directory: Path | None = None)`; settings section `harvest` (`HarvestSettings`).
- **Output Contract:** - **Entry functions:**
    - `api.build_http_client(context: RuntimeContext, mode: FixtureMode) -> PoliteHttpClient`
    - `api.run_harvest(context: RuntimeContext, query: HarvestQuery, providers: Sequence[HarvestProvider], http: PoliteHttpClient) -> HarvestBatch`
    - `api.user_agent(context: RuntimeContext) -> str` (`RAG-Forge/1.0 (contact: <harvest.contact_email>)`, or `RAG-Forge/1.0 (local research tool)` when empty)
  - **HTTP client (`Protocol`):** `PoliteHttpClient` with `get_json(url: str, params: Mapping[str, str], headers: Mapping[str, str] | None = None, secret_params: Mapping[str, str] | None = None) -> JsonValue`, `get_text(url: str, params: Mapping[str, str], headers: Mapping[str, str] | None = None, secret_params: Mapping[str, str] | None = None) -> str`, `post_json(url: str, body: Mapping[str, JsonValue], headers: Mapping[str, str] | None = None) -> JsonValue`, and `post_form(url: str, form: Mapping[str, str], headers: Mapping[str, str] | None = None) -> JsonValue`.
  - **Provider seam:**
    - `HarvestProvider` Protocol: `@property name -> str`, `@property source_kinds -> tuple[SourceKind, ...]`, `@property priority_rank -> int`, `@property supported_languages -> frozenset[LanguageCode] | None` (`None` means every language), `search(query: HarvestQuery, http: PoliteHttpClient) -> tuple[DiscoveredCandidate, ...]`
    - `OpenAccessLocator` Protocol: `locate(doi: str, http: PoliteHttpClient) -> tuple[str, ...]`
    - `DiscoveredCandidate(provider_name: str, provider_priority_rank: int, source_kind: SourceKind, title: str, authors: tuple[str, ...], publication_year: int | None, doi: str | None, isbn: str | None, arxiv_id: str | None, landing_url: str, open_download_urls: tuple[str, ...], abstract_or_snippet: str, license_label: str | None, language: LanguageCode | None, language_from_record: bool)`
  - **Results:**
    - `ProviderStatus(provider_name: str, status: Literal["ok", "rate_limited", "timeout", "error", "skipped_unconfigured"], candidate_count: int, message: str | None = None)`
    - `HarvestBatch(topic_slug: str, candidates: tuple[DiscoveredCandidate, ...], provider_statuses: tuple[ProviderStatus, ...])`
  - **Settings model:** `HarvestSettings`.
  - **Exceptions that set a provider's status:** `ProviderNotConfigured(message: str)`, `ProviderRateLimited(message: str)`, `ProviderTimeout(message: str)`, `ProviderResponseInvalid(message: str)` and `ProviderHttpError(status_code: int, url: str)`, raised for any non-2xx answer that is not retried.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M06 ACCEPTANCE: PASS (10/10 checks)`.

- **Command:** `run.bat verify M06`. It runs three fake providers against a local test server, with the timeout set to 2 seconds for the test.
- **Checks (10):**
  1. `[PASS] Results from 2 healthy providers are kept when the third answers "429 Too Many Requests"`
  2. `[PASS] The busy provider was retried 3 times, waiting as long as the server asked`
  3. `[PASS] A provider that hangs is stopped after 2 seconds (test setting) and marked as timed out`
  4. `[PASS] A provider with no key is skipped as not configured, and the search continues`
  5. `[PASS] A provider that sends a damaged answer is marked as an error, and the others are kept`
  6. `[PASS] A replayed recording gives the same results as the live test server`
  7. `[PASS] Searches in English, Japanese and Arabic reach a provider that covers every language as 3 requests and an English-only provider as 1, and each result keeps its language`
  8. `[PASS] No request left this computer`
  9. `[PASS] All automated tests of this module passed`
  10. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M06 ACCEPTANCE: PASS (10/10 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M06 harvest_core`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M06_harvest_core/tests/acceptance.golden.txt`. `run.bat verify M06` refuses to run if that file changes.
- [ ] `run.bat gate check M06` ends with `GATE: PASS`.
- [ ] `run.bat verify M06` ends with `M06 ACCEPTANCE: PASS (10/10 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M06_harvest_core/agent-logs/06-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M06`.

## Comments
