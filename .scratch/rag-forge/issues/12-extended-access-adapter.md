# 12: M12 Extended Access Adapter

Status: ready-for-agent
Blocked by: 01, 02, 11
Golden SHA-256: ab264f702b5c71361b4ece7eb001086b0a6ab40f15308b0e6ba6e40bbeffb353

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M12 — Extended Access Adapter". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

**Scope note:** Optional module. It is fully inactive unless `config/extended_sources_config.yaml` has `enabled: true` and at least one enabled source with a non-empty `base_url` (risk R-10, decided by the owner on 2026-12-08). The step engine is pattern-agnostic: page patterns live only in `selectors.yaml`.

## What to build

Implements M11's `ExtendedAccessPort` for operator-defined Extended Source Endpoints.
  - **Pattern-agnostic code.** One selector-driven step engine (navigate, wait, detect a challenge, extract the final URL and headers, return) serves every endpoint. Only the selectors are pattern-specific.
  - **Patterns are data.** The shipped `selectors.yaml` blocks (`academic_portal`, `aggregated_library`) are starting defaults that the operator may replace, extend or remove. A new pattern is a new `adapters.<name>` block plus a `sources.<name>` entry, with no code change.
  - **Link, not file.** It returns a download link and the session headers, never a file, so M11 stays the only writer of `.staging/`.
  - **No addresses in code.** Endpoint URLs come only from git-ignored config, so `src/` holds no web addresses.
  - **Protections.** It runs startup health checks with fallback rotation, uses standard Playwright with jittered delays, and skips a URL for the rest of the run after 3 consecutive failures.
  - **Operator handoff.** Visible Browser Handoff goes through an injected `OperatorHandoff`. In Full-Auto Mode M12 never waits: it returns `handoff_deferred`.

- **Rules:** 
  - **Endpoint choice:**
    - A source is tried when the target has one of its `supported_identifiers`.
    - Matching sources are tried in the order listed under `sources:`.
    - For each source: `base_url`, then its `fallback_urls`, then the URLs in `mirrors_file` in file order.
  - **Health probe.** `check_endpoints` opens each URL in that order with Playwright `goto` and `health_check_timeout_seconds`. An HTTP status of 400 or more, or a timeout, moves to the next URL with the warning "Check config/extended_sources_config.yaml". The first URL that answers becomes `active_url` (`healthy` when it is `base_url`, otherwise `rotated_healthy`).
  - **Failures.** A navigation error, a timeout or a missing `download_link` match is one failure of that URL. After 3 consecutive failures, the URL is skipped for the rest of the run and the next URL in order is used.
  - **Identifier.** The identifier typed into `search_input` is the first one, in the order of the source's `supported_identifiers`, that the target has: `doi` is `target.doi`, `isbn` is `target.isbn` and `title` is `target.title`.
  - **Step engine** (selectors from `adapters.<adapter>`; a step whose selector key is absent is skipped):
    1. Open the endpoint URL and wait for the page to load.
    2. `search_input`: fill it with the identifier, then click `submit_button` when present, else press Enter.
    3. `result_items`: open the first match's link.
    4. `mirror_links`: open the first match's link.
    5. `download_link` (required): return the first match's `href`, or its `src` when it has no `href` (iframe and embed elements), resolved against the page URL, as `resolved_url`. Return the browser's cookies for that URL (`context.cookies([resolved_url])`) as `SessionCookie`s, plus the browser's `User-Agent` and the page URL as `Referer`.
  - **Challenges.** After every navigation, when any `challenge_indicators` selector matches:
    - in Full-Auto Mode the result is `handoff_deferred`;
    - in Review-Plan Mode `handoff.request` is called, and the implementer of `OperatorHandoff` enforces `timeout_seconds`. `done` re-checks the indicators and continues from the current step; `skip` gives `unavailable`; `timed_out` gives `handoff_deferred`.
  - **Browser mode.** Chromium runs headless in Full-Auto Mode and visible (headed) in Review-Plan Mode, so the operator sees the very page that needs them.
  - **Selector validation.** `check_endpoints` marks a source `invalid_selectors`, and never opens it, when its adapter is missing (warning "selectors.yaml: adapter <name> not found") or has no `download_link` (warning "selectors.yaml: adapter <name> has no download_link").
  - **Browser installation.** `install_browser` runs `sys.executable -m playwright install chromium` with `PLAYWRIGHT_BROWSERS_PATH=paths.browsers_dir` set in that subprocess's environment. The download is a few hundred MB.
  - **No addresses.** `src/` contains no `http://` or `https://` string.

## Interface

- **Folder:** `modules/M12_extended_access_adapter/`, package `m12_extended_access`
- **Depends On:** M02, M11 (runtime library: playwright).
- **Input Contract:** 
  - **Calls:** `AcquisitionTarget` (from M11) and an `OperatorHandoff` Protocol: `request(notice: HandoffNotice) -> HandoffDecision`.
  - **Handoff models:**
    - `HandoffNotice(handoff_id, canonical_id, title, page_url, instruction, timeout_seconds: int)`
    - `HandoffDecision(action: Literal["done", "skip", "timed_out"])`
  - **Config files** (existing schema, kept unchanged; the models list every shipped key, because they forbid extra keys):
    - `extended_sources_config.yaml`: `schema_version: str`, `enabled: bool`, `request_delay_seconds {min: float, max: float}`, `health_check_timeout_seconds: int`, `human_handoff_timeout_seconds: int` and `mirrors_file: str`, plus `sources.<source_name> {enabled: bool, adapter: str, base_url: str, fallback_urls: tuple[str, ...], supported_identifiers: tuple[Literal["doi", "isbn", "title"], ...]}`. `mirrors_file` must resolve inside `config/`; when it is absent, `PortablePaths.extended_sources_mirrors_file` is used.
    - `selectors.yaml`: `version: str` and `adapters.<name>` with `download_link: str` (required) and optional `search_input: str`, `submit_button: str`, `result_items: str`, `mirror_links: str` and `challenge_indicators: tuple[str, ...]`. `selectors.local.yaml` is deep-merged over it key by key, and only the merged result is validated.
- **Output Contract:** 
  - **Entry functions:**
    - `api.is_configured(context) -> bool`: reads only `extended_sources_config.yaml` and applies the activation rule in the status line
    - `api.build_extended_access(context, handoff, execution_mode, health: tuple[EndpointHealthReport, ...]) -> ExtendedAccessPort`: each source starts at its report's `active_url`, and sources reported `degraded_unavailable` or `invalid_selectors` are not tried
    - `api.check_endpoints(context) -> tuple[EndpointHealthReport, ...]`
    - `api.install_browser(context) -> InstallReport(ok: bool, detail)`
  - **Health report:** `EndpointHealthReport(source_name, configured_url?, active_url?, status: Literal["skipped_unconfigured", "healthy", "rotated_healthy", "degraded_unavailable", "invalid_selectors"], http_status: int?, warning_message?)`.
  - **Commands:** `rag-forge-m12 install-browser`, `demo-handoff` and `self-test`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M12 ACCEPTANCE: PASS (11/11 checks)`.

- **Command:** run `run.bat m12 install-browser` once, then `run.bat verify M12`.
- **Checks (11):**
  1. `[PASS] With no endpoint address filled in, the step is skipped as not configured, no browser starts and no selector file is read`
  2. `[PASS] An endpoint answering 503 gives the warning "Check config/extended_sources_config.yaml" and switches to the backup address`
  3. `[PASS] On the test DOI portal, the default "academic_portal" steps find the download link and hand it to the staging guard`
  4. `[PASS] A new page pattern added only in the test selector files (search box, result list, mirror list, download link) works without any code change`
  5. `[PASS] A selector block without a download link is refused with "selectors.yaml: adapter test_pattern has no download_link"`
  6. `[PASS] A sign-in page in Full-Auto Mode defers the source for the operator, and the build goes on`
  7. `[PASS] In Review-Plan Mode, an operator who does not answer within 3 seconds (test setting) is treated as no answer, and the source is deferred`
  8. `[PASS] An endpoint that fails 3 times in a row is skipped for the rest of the run`
  9. `[PASS] The module's code contains 0 web addresses`
  10. `[PASS] All automated tests of this module passed`
  11. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M12 ACCEPTANCE: PASS (11/11 checks)`, then `RUNTIME LOG: <path>`.
- **Manual check:** run `run.bat m12 demo-handoff`. A visible browser opens a test sign-in page. After you click Sign in, the console prints `Resumed after operator action` (this line is not counted in the checks).

## Definition of done

- [ ] First step: run `run.bat gate new-module M12 extended_access_adapter`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M12_extended_access_adapter/tests/acceptance.golden.txt`. `run.bat verify M12` refuses to run if that file changes.
- [ ] `run.bat gate check M12` ends with `GATE: PASS`.
- [ ] `run.bat verify M12` ends with `M12 ACCEPTANCE: PASS (11/11 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M12_extended_access_adapter/agent-logs/12-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M12`.

## Comments
