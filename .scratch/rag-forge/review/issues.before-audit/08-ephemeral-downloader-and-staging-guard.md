# 08: M08 Ephemeral Downloader and Staging Guard

**What to build:** The single-file disk-hygiene enforcement module owning the exclusive staging directory lock, unconditional startup orphan sweep, streaming HTTP download enforcing configurable hard limits (default 1 GB max size, 30-minute download timeout, 3 retry attempts), streaming SHA-256 content hashing, dynamic `importlib` fallback delegation to M07 when open URLs are unavailable or fail, and a context-managed Staged Artifact Lease that unconditionally deletes the staged raw file upon exit regardless of success, rejection, timeout, or unhandled crash.

**Blocked by:** 01: M01 Quality Gate and Workspace Guard, 02: M02 Runtime Config and Observability, 07: M07 Extended Access Resolver

**Status:** ready-for-agent

- [ ] On startup, any pre-existing leftover file in the staging directory is immediately deleted and logged before new downloads begin.
- [ ] While a Staged Artifact Lease is active, peak file count in the staging directory never exceeds one, and attempting a concurrent lease fails deterministically with a lock violation.
- [ ] Exiting the Staged Artifact Lease—whether after normal completion, forced exception, byte-limit overflow, or download timeout—leaves zero files in the staging directory.
- [ ] Oversized streams abort immediately upon crossing the configured byte cap without downloading the full payload, and retries stop cleanly at the configured attempt limit.
- [ ] When primary open URLs return closed/unavailable responses, the downloader loads M07 dynamically via `importlib` (never static domain import) and still guarantees unconditional deletion of any retrieved file upon lease exit.
- [ ] Module passes its deterministic local-server CLI acceptance test and clears the M01 quality gate.
