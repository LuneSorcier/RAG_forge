# 02: M02 Runtime Config and Observability

**What to build:** A portable relative-path resolver, validated runtime configuration loader, guided first-run config initializer, secret redaction engine, and Dual Logging writer supporting per-module agent logs and root end-to-end application runtime logs, together with typed Depth Profile budgets (`Quick`: 15, `Standard`: 40, `Deep`: 100, `Mariana Deep`: 250) and per-source safety limits (1 GB max download, 30-minute download timeout, 15-minute extraction timeout, 3 retries).

**Blocked by:** 01: M01 Quality Gate and Workspace Guard

**Status:** ready-for-agent

- [ ] Moving the repository root to any arbitrary directory resolves all runtime, staging, config, knowledge-base, and log locations strictly as relative paths with zero hardcoded absolute paths.
- [ ] Loading runtime settings validates Depth Profiles, per-source limits, LLM provider selection, embedding settings, and git-ignored secret environment variables, rejecting invalid configurations with clear operator-readable diagnostics.
- [ ] Dual Logging emits structured JSONL events to root end-to-end application logs and validates per-module agent log entries independently without cross-contaminating streams.
- [ ] Configured API keys and tokens are automatically redacted from all emitted log lines and serialized diagnostics before hitting disk.
- [ ] Module passes its deterministic CLI acceptance test and clears the M01 quality gate with zero warnings or comments.
