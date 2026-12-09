# 11: M11 Staging Guard and Downloader

Status: ready-for-agent
Blocked by: 01, 02
Golden SHA-256: 4f3441db685a445a6a76db03a2a0e60cc60ee024b1e64c3148e5ab4fa0a85549

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M11 — Staging Guard and Downloader". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Owns `.staging/`, the per-folder build lock, SSRF-checked bounded downloads with streaming SHA-256, `ExtendedAccessPort`, and unconditional single-file lease deletion on every exit path.

- **Rules:** - **Build lock.** The lock is `filelock.FileLock(paths.locks_dir/"build.lock", timeout=0)`, held for the whole guard. The OS releases it when the process dies.
  - **Order of attempts:**
    1. Each link in order, each tried up to `max_attempts` times.
    2. Then `extended.find(target)`. A `resolved_url` is downloaded with the same limits and channel `extended_access`. Its cookies go into an `httpx.Cookies` jar with their domain and path, so they survive redirects within that domain, and its headers are sent. Cookie values are never logged. `handoff_deferred` becomes `deferred_human`. Everything else becomes `unavailable`.
  - **Private networks.** Before connecting, the host is resolved. Loopback, private, link-local, multicast and reserved addresses are refused, except loopback ports listed in `DestinationPolicy`. A refusal counts as a failed link.
  - **Deletion.** On exit, the raw file is deleted, retrying for up to `delete_retry_seconds`. If it still exists, `StagingDeleteFailed` stops the build, and the next startup sweep deletes it.

## Interface

- **Folder:** `modules/M11_staging_guard_and_downloader/`, package `m11_staging_guard`
- **Depends On:** M02 (runtime libraries: httpx, filelock).
- **Input Contract:** - `TargetLink(url: str, channel: Literal["open_link", "open_access_locator"])`
  - `AcquisitionTarget(canonical_id: CanonicalSourceId, source_kind: SourceKind, title: str, doi: str | None = None, isbn: str | None = None, links: tuple[TargetLink, ...] = ())`
  - `DownloadLimits(max_bytes: int, timeout_seconds: float, max_attempts: int)`
  - `DestinationPolicy(user_agent: str, allowed_loopback_ports: tuple[int, ...] = ())`: every download sends `user_agent`
  - an injected `ExtendedAccessPort` (`NoExtendedAccess` when disabled)
  - settings section `staging` (`StagingSettings`)
- **Output Contract:** - **Entry functions:**
    - `api.limits_from_settings(context: RuntimeContext) -> DownloadLimits`
    - `api.open_staging_guard(context: RuntimeContext, limits: DownloadLimits, policy: DestinationPolicy, extended: ExtendedAccessPort) -> AbstractContextManager[StagingGuard]`: takes the build lock and sweeps leftovers on entry
  - **Guard (`Protocol`):** `StagingGuard.acquire(target: AcquisitionTarget) -> AbstractContextManager[StagingOutcome]`.
  - **Results:**
    - `StagingOutcome(status: Literal["staged", "exceeded_byte_limit", "timed_out", "unavailable", "deferred_human", "failed"], artifact: StagedArtifact | None = None, failure_reason: str | None = None)`
    - `StagedArtifact(canonical_id: CanonicalSourceId, acquisition_channel: Literal["open_link", "open_access_locator", "extended_access"], resolved_url: str, path: Path, byte_size: int, sha256_hex: str, content_type_header: str | None = None, attempts_used: int)`
  - **Extended access port:**
    - `ExtendedAccessPort` Protocol: `find(target: AcquisitionTarget) -> ExtendedFetchResult`
    - `SessionCookie(name: str, value: SecretStr, domain: str, path: str)`
    - `ExtendedFetchResult(status: Literal["resolved_url", "handoff_deferred", "unavailable", "skipped_unconfigured", "error"], resolved_url: str | None = None, cookies: tuple[SessionCookie, ...] = (), request_headers: tuple[tuple[str, str], ...] = (), detail: str)` (`request_headers` holds only `User-Agent` and `Referer`)
    - `NoExtendedAccess` adapter
  - **Settings model:** `StagingSettings`.
  - **Errors:** `BuildFolderBusy(Exception)` (`"Another build is using this app folder"`) and `StagingDeleteFailed(path: Path)` (`"Cannot delete the raw file <path>; close any program using it"`).

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M11 ACCEPTANCE: PASS (13/13 checks)`.

- **Command:** `run.bat verify M11`. It uses temporary folders and a local test server, with limits shrunk to 1 MB, 3 seconds and 3 attempts.
- **Checks (13):**
  1. `[PASS] A leftover file from a crash is removed at startup`
  2. `[PASS] A normal download is stored, then deleted when processing of that file ends`
  3. `[PASS] A 5 MB file is stopped as soon as it passes 1 MB (test setting)`
  4. `[PASS] A stalled server is dropped after 3 seconds (test setting)`
  5. `[PASS] A failing link is tried 3 times, then given up`
  6. `[PASS] When the open links fail, the optional extended route (test version) supplies a new link, and that file is also deleted`
  7. `[PASS] A second build started at the same time is refused with "Another build is using this app folder"`
  8. `[PASS] After a simulated crash during processing, the staging folder is empty`
  9. `[PASS] A link to this computer or the local network (such as 192.168.1.10) is refused`
  10. `[PASS] A raw file that cannot be deleted stops the build with a message naming the file`
  11. `[PASS] All automated tests of this module passed`
  12. `[PASS] The run log has entries from this module and does not contain the test key`
  13. `[PASS] The judge's own folder watcher saw at most 1 raw file, and 0 at the end`
- **Final line:** `M11 ACCEPTANCE: PASS (13/13 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M11 staging_guard_and_downloader`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M11_staging_guard_and_downloader/tests/acceptance.golden.txt`. `run.bat verify M11` refuses to run if that file changes.
- [ ] `run.bat gate check M11` ends with `GATE: PASS`.
- [ ] `run.bat verify M11` ends with `M11 ACCEPTANCE: PASS (13/13 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M11_staging_guard_and_downloader/agent-logs/11-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M11`.

## Comments
