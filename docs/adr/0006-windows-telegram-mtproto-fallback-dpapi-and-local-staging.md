# Windows Telegram MTProto Fallback, DPAPI Storage, and Local-File Staging Seam

Status: accepted (extends ADR-0005; leaves the Playwright extended-access adapter and M11 HTTP/SSRF downloader unchanged)

`M12_extended_access_adapter` adds a Windows-only MTProto user-account fallback (`TelegramDocsAdapter`, adapter key `telegram_docs`) alongside the existing Playwright browser adapter. Operator credentials, target bot/group handles, and the Telethon `StringSession` are stored per machine in `var/settings/telegram.json` encrypted with Windows DPAPI, guarded by a single-session lock (`var/telegram.lock`), and cached in `var/telegram_cache.db` + `var/incoming/`. Fetched documents cross the M12-to-M11 boundary via a typed `LocalFileSpec` copy-to-staging seam without touching M11's HTTP streaming or SSRF allowlist.

## Considered Options

- **Credential and session storage: Windows DPAPI (`var/settings/telegram.json`) vs. `config/secrets.env` or plaintext YAML.**
  - Storing MTProto sessions or `api_hash` in `config/secrets.env` mixes long-lived personal account sessions with LLM API keys and risks accidental exposure when operators share `config/` templates.
  - Encrypting `api_hash` and `session` at rest with `crypt32.dll` `CryptProtectData` (`CRYPTPROTECT_UI_FORBIDDEN = 0x1`), restricting file DACLs to the current Windows account via list-arg `icacls`, gitignoring `var/`, and redacting `api_hash`, `session`, and `phone` in `RunLogSink` keeps secrets per-user, per-PC, and out of git and logs.
  - The Web UI (`M17` via `M17 -> M15 -> M12`) and headless CLI (`rag-forge-tg`) share the same store, `var/telegram.lock` single-session guard, and atomic `ruamel.yaml` config writer.
- **M12-to-M11 handoff: `LocalFileSpec` copy into `.staging/` vs. `file://` URLs or bypassing M11.**
  - Passing `file://` through M11's HTTP downloader would force weakening M11's SSRF and scheme guardrails (`downloader.py`, `stream.py`, `destination.py`).
  - Moving files directly out of `var/incoming/` into `.staging/` would let M11's `acquire()` cleanup delete the 7-day cache copy.
  - Adding `ExtendedFetchStatus = "local_file"` with a frozen `LocalFileSpec` (path, ext, size, 64-hex SHA-256, `tg://` source URI) lets `ManagedStagingGuard._stage_local_file()` (via `local_stage.stage_local_file()`) verify path containment, symlink/junction ancestry, file type, size cap, and SHA-256 digest and copy the bytes into a freshly leased `.staging/` path. `acquire()`'s `finally` block deletes only the `.staging/` copy while preserving the 7-day cache and making zero HTTP/SSRF calls.
- **Migration and rollback: static coexistence vs. replacing the Playwright adapter.**
  - `M12/assembly.py` dispatches statically to `TelegramDocsAdapter` and/or `ExtendedAccessAdapter` based on `config/extended_sources_config.yaml` (preserving M01's ban on dynamic imports).
  - Enabling `telegram_docs` via the UI or CLI flips legacy source entries to `enabled: false` without deleting them, and `doctor.py` / `health.py` skip Chromium requirements whenever `telegram_docs` is the only active fallback.
  - Rolling back to the Playwright fallback or disabling Telegram requires only flipping `enabled` in `config/extended_sources_config.yaml` (or toggling off on `/settings/sources/telegram`), with zero edits to Playwright's `access.py`, `engine.py`, or `playwright_driver.py`.

## Consequences

- `var/` (`var/settings/telegram.json`, `var/telegram_cache.db`, `var/telegram.lock`, `var/incoming/`) is gitignored and strictly machine-local; moving a checkout to another PC requires re-authenticating in `/settings/sources/telegram` or `uv run rag-forge-tg login`.
- Only one Telegram MTProto session may run per workspace at a time; overlapping Web UI actions fail fast with `HTTP 409`, overlapping CLI commands exit `1`, and overlapping best-effort pipeline builds skip Telegram cleanly rather than competing over Telegram auth keys.
- `M11` HTTP/SSRF modules (`downloader.py`, `stream.py`, `destination.py`) and `M12` Playwright modules (`access.py`, `engine.py`, `playwright_driver.py`) remain unchanged and independently testable.
