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
- **Open question escalated to the owner (risk R-10 in `.scratch/rag-forge/spec.md`):** the shipped `selectors.yaml` and the "mirror" wording fit shadow-library mirrors more than licensed institutional portals. M12 stays `needs-info` until the owner confirms the permitted scope, or removes M12 from v1.
