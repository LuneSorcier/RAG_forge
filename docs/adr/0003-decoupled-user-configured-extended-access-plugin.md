# Decoupled User-Configured Extended Access Plugin Boundary

Status: superseded in part by ADR-0005 (loading mechanism, module names and paths)

Extended web-source resolution lives exclusively inside `modules/M07_extended_access_resolver/src/resolvers/extended_access/`, is loaded dynamically by `M08` through an `importlib` adapter seam rather than direct domain imports, contains zero hardcoded domains or mirror URLs, uses standard Playwright without anti-bot or fingerprint-evasion tooling (`playwright-stealth` is explicitly excluded), and relies on Visible Browser Handoff whenever a user-configured portal requires sign-in or human verification.

## Considered Options

- **Top-level `resolvers/extended_access/` directory vs. Isolated Module Namespace:** Placing the `resolvers.extended_access` package namespace inside `modules/M07_extended_access_resolver/src/` satisfies both the Poka-Yoke folder-isolation rule and the decoupled resolver import contract.
- **Hardcoded Fallback Mirrors vs. Externalized Runtime Config:** Hardcoding domains contradicts runtime configuration decoupling and introduces maintenance and compliance risk; all primary endpoints (`config/extended_sources_config.yaml`) and optional fallback URLs (`config/extended_sources_mirrors.txt`) are strictly user-supplied and git-ignored, while DOM selectors are versioned in `config/selectors.yaml`.

## Consequences

- Leaving `extended_sources_config.yaml` unconfigured or empty causes `M07` to skip gracefully with zero failure impact on Primary Open Sources.
- Startup health checks (`HTTP 404/503`/timeout) surface an actionable warning pointing the operator to `config/extended_sources_config.yaml` and degrade cleanly to Primary Open Sources.

## Amendment (2026-12-08, architecture audit)

- **Still in force:** no hardcoded domains or mirror lists in code; standard Playwright with no anti-bot or fingerprint-evasion tooling; Visible Browser Handoff; health checks with an actionable warning; git-ignored endpoint config.
- **Replaced:** the `importlib` loading through `modules/M07_extended_access_resolver/src/resolvers/extended_access/`. Extended access is now `M12_extended_access_adapter`. It implements a port owned by `M11_staging_guard_and_downloader` and is injected by `M15_pipeline_orchestrator` (ADR-0005). It returns a download link and never writes files.
- **Owner decision on risk R-10 (2026-12-08):** M12 stays in v1 as an optional, user-configured extended access layer. The application is agnostic to what an endpoint is (a DOI portal, a search-driven index, a login-gated repository or any user-defined pattern). The code logic (navigate, wait, detect a challenge, extract the final URL and headers, return) is pattern-agnostic, and only the selectors are pattern-specific. The shipped `selectors.yaml` blocks (`academic_portal`, `aggregated_library`) are starting defaults that the operator may replace, extend or remove; new patterns need only YAML and config edits. "Open-mirror" in the glossary describes how content is resolved, not what the endpoint is. M12 is fully inactive when `extended_sources_config.yaml` has no populated `base_url`: no browser, health check or selector file is loaded. Working without M12 is the graceful-degradation path, not a reason to leave it out. CAPTCHA solving, fingerprint evasion and paywall-circumvention logic remain out of scope, and the choice of endpoints rests with the operator.
- **Owner decision on risk R-23 (2026-12-08):** the keyless `ddgs` web-search library stays in M09 and is enabled by default, although it depends on `primp`, a browser-fingerprint impersonation client. This is a named exception for that one dependency; extended access in M12 still uses standard Playwright with no evasion tooling.
