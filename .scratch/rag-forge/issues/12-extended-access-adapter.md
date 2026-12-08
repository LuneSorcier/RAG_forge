# 12: M12 Extended Access Adapter

Status: needs-info
Blocked by: 01, 02, 11
Golden SHA-256: 2e892f7bfc60a6ce7fa7c58fbcd3189dd9cbefeb69e24d813f94b18e6e11b722

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M12 — Extended Access Adapter". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

**Why needs-info:** Waiting for the owner's decision on risk R-10 (extended access terms and authorization) in spec.md.

## What to build

Implements M11's `ExtendedAccessPort` for Extended Source Endpoints. It returns a download link and the session headers, never a file, so M11 stays the only writer of `.staging/`.
  - **No addresses in code.** Endpoint URLs come only from git-ignored config, so `src/` holds no web addresses.
  - **Protections.** It runs startup health checks with fallback rotation, uses standard Playwright with jittered delays, and skips an endpoint for the rest of the run after 3 consecutive failures.
  - **Operator handoff.** Visible Browser Handoff goes through an injected `OperatorHandoff`. In Full-Auto Mode M12 never waits: it returns `handoff_deferred`.

- **Rules:** 
  - **Endpoint choice:**
    - A source is tried when the target has one of its `supported_identifiers`.
    - Matching sources are tried in the order listed under `sources:`.
    - For each source: `base_url`, then its `fallback_urls`, then the URLs in `mirrors_file` in file order.
  - **Flow (selectors from `adapters.<adapter>`):**
    1. Open the URL.
    2. Fill `search_input` with the identifier and click `submit_button`.
    3. For `aggregated_library` only: open the first `result_items` link, then the first `mirror_links` link.
    4. Return the first `download_link` href as `resolved_url`, plus the page's cookies as one `Cookie` header.
  - **Challenges.** When any `challenge_indicators` selector matches:
    - in Full-Auto Mode the result is `handoff_deferred`;
    - in Review-Plan Mode `handoff.request` is called, and the implementer of `OperatorHandoff` enforces `timeout_seconds` and returns `timed_out`.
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
  - **Config files** (existing schema, kept unchanged):
    - `extended_sources_config.yaml`: `enabled`, `request_delay_seconds {min, max}`, `health_check_timeout_seconds`, `human_handoff_timeout_seconds` and `mirrors_file`, plus `sources.<source_name> {enabled, adapter, base_url, fallback_urls, supported_identifiers}`
    - `selectors.yaml`, overridden key by key by `selectors.local.yaml`
- **Output Contract:** 
  - **Entry functions:**
    - `api.build_extended_access(context, handoff, execution_mode) -> ExtendedAccessPort`
    - `api.check_endpoints(context) -> tuple[EndpointHealthReport, ...]`
    - `api.install_browser(context) -> InstallReport(ok: bool, detail)`
  - **Health report:** `EndpointHealthReport(source_name, configured_url?, active_url?, status: Literal["skipped_unconfigured", "healthy", "rotated_healthy", "degraded_unavailable"], http_status: int?, warning_message?)`.
  - **Commands:** `rag-forge-m12 install-browser`, `demo-handoff` and `self-test`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M12 ACCEPTANCE: PASS (9/9 checks)`.

- **Command:** run `run.bat m12 install-browser` once, then `run.bat verify M12`.
- **Checks (9):**
  1. `[PASS] With no endpoint configured, the step is skipped as not configured and no browser opens`
  2. `[PASS] An endpoint answering 503 gives the warning "Check config/extended_sources_config.yaml" and switches to the backup address`
  3. `[PASS] On the test portal, the download link is found using the test page-layout file (Selector Manifest) and handed to the staging guard`
  4. `[PASS] A sign-in page in Full-Auto Mode defers the source for the operator, and the build goes on`
  5. `[PASS] In Review-Plan Mode, an operator who does not answer within 3 seconds (test setting) is treated as no answer, and the source is deferred`
  6. `[PASS] An endpoint that fails 3 times in a row is skipped for the rest of the run`
  7. `[PASS] The module's code contains 0 web addresses`
  8. `[PASS] All automated tests of this module passed`
  9. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M12 ACCEPTANCE: PASS (9/9 checks)`, then `RUNTIME LOG: <path>`.
- **Manual check:** run `run.bat m12 demo-handoff`. A visible browser opens a test sign-in page. After you click Sign in, the console prints `Resumed after operator action` (this line is not counted in the checks).

## Definition of done

- [ ] First step: run `run.bat gate new-module M12 extended_access_adapter`.
- [ ] Before writing code, the check sentences above are committed, one per line in this order, as `modules/M12_extended_access_adapter/tests/acceptance.golden.txt`. `run.bat verify M12` refuses to run if that file changes.
- [ ] `run.bat gate check M12` ends with `GATE: PASS`.
- [ ] `run.bat verify M12` ends with `M12 ACCEPTANCE: PASS (9/9 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M12_extended_access_adapter/agent-logs/12-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M12`.

## Comments
