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
  - `NoExtendedAccess` is the default whenever `config/extended_sources_config.yaml` is missing or empty.

## Consequences

- `runtime_config.yaml` no longer has an `extended_access.plugin_module` key.
- M12 can be left out of a build entirely. The pipeline then behaves as if extended access were unconfigured.
- Whether M12 should be built at all, and under which access terms, is an open owner decision tracked as risk R-10 in `.scratch/rag-forge/spec.md`. Its ticket stays `needs-info` until that decision is recorded.
