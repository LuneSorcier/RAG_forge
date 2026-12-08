# Consumer-Owned Extended Access Port Injected by the Orchestrator

Status: accepted (supersedes the loading mechanism and module numbers in ADR-0003; the no-hardcoded-domains, standard-Playwright and Visible Browser Handoff decisions of ADR-0003 still stand)

The staging module (`M11_staging_guard_and_downloader`) owns the `ExtendedAccessPort` Protocol and a `NoExtendedAccess` adapter. The optional `M12_extended_access_adapter` implements that Protocol and depends on M11. The orchestrator (`M15_pipeline_orchestrator`) is the only place that chooses which adapter to pass in. No module loads code by name: `importlib.import_module`, `__import__`, `spec_from_file_location`, `exec` and `eval` are banned by the M01 gate.

## Considered Options

- **Dynamic import by configured module path (ADR-0003) vs. a Protocol owned by the consumer and injected by the composition root.**
  - Under strict type checking, a dynamically loaded object types as `Any`. Every use is then an error, and a comment-free codebase has no way to silence it.
  - Loading by name also hides the real dependency from the import-contract gate.
  - With injection, the dependency is a normal declared import, and M11 tests with a fake adapter.
- **Port owned by the extended-access module vs. owned by M11.**
  - If M12 owned the Protocol, M11 would have to import M12, an optional and higher-risk module.
  - With M11 owning it, the optional module can be deleted without touching M11.
- **One adapter vs. two.**
  - `NoExtendedAccess` and the M12 adapter are two real adapters, so the seam is real.
  - `NoExtendedAccess` is the default whenever `config/extended_sources_config.yaml` is missing, disabled, or has no source with a populated `base_url`. M12's `is_configured` reads only that file, so the decision never starts a browser.

## Consequences

- `runtime_config.yaml` no longer has an `extended_access.plugin_module` key.
- M12 can be left out of a build entirely. The pipeline then behaves as if extended access were unconfigured.
- The owner decided risk R-10 on 2026-12-08: M12 is built in v1 (ticket 12) and wired by ticket 19, both ready-for-agent (see the ADR-0003 amendment).
