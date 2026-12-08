# 07: M07 Extended Access Resolver

**What to build:** A strictly isolated, dynamically loadable extended web-source plugin loaded via `importlib` that reads endpoint URLs exclusively through `get_current_url(source_name)` from git-ignored user runtime configuration and optional user-supplied fallback mirror lists (zero hardcoded domains), loads versioned DOM rules from the Selector Manifest, performs startup HTTP health checks with actionable 404/503 warnings and graceful fallback, automates configured academic portal (DOI) and aggregated library (Title/ISBN/DOI) flows via standard Playwright with polite jittered 3–7 second delays (no anti-bot or fingerprint-evasion tooling), and switches to Visible Browser Handoff whenever a portal requires human sign-in or interactive verification.

**Blocked by:** 01: M01 Quality Gate and Workspace Guard, 02: M02 Runtime Config and Observability

**Status:** ready-for-agent

- [ ] Static verification confirms zero hardcoded external domain names, zero hardcoded mirror lists, and zero anti-bot evasion dependencies exist inside the module.
- [ ] When extended source runtime configuration is missing or has empty base URLs, startup health check and resolution skip gracefully without errors.
- [ ] When a configured primary endpoint returns HTTP 404 or 503 against a local mock HTTP server, startup health check emits the actionable warning pointing to extended source config, rotates cleanly to the user-configured fallback URL if provided, and degrades gracefully if all fail.
- [ ] Against a local mock HTTP portal server, standard Playwright automation reads selectors from the versioned Selector Manifest, downloads the file to the caller-specified staging path, and triggers Visible Browser Handoff when a simulated challenge/login element appears.
- [ ] Module depends only on M01 and M02, loads dynamically via `importlib`, passes its offline CLI acceptance test, and clears the M01 quality gate.
