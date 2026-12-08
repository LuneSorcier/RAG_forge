# 11: M11 Stream Pipeline Orchestrator and CLI

**What to build:** The end-to-end streaming pipeline orchestrator and headless CLI wiring M04 through M10 together: startup M07 extended-endpoint health banner with graceful degradation, Full-Auto Mode (default) and Review-Plan Mode (pause after M06 to honor unchecked sources), strict sequential one-source-at-a-time streaming (`M08 lease → M09 extract/verify → M10 atomic commit → M08 unlink`), crash-safe resume from persisted Acquisition Plan and committed provenance state, end-to-end root application runtime logging, and operator CLI commands (`init`, `build`, `resume`, `query`, `inspect`, `doctor`).

**Blocked by:** 01: M01 Quality Gate and Workspace Guard, 02: M02 Runtime Config and Observability, 03: M03 LLM and Embedding Engine, 04: M04 Semantic Query Planner, 05: M05 Primary Source Harvesters, 06: M06 Dedup and Acquisition Planner, 07: M07 Extended Access Resolver, 08: M08 Ephemeral Downloader and Staging Guard, 09: M09 Content Extractor OCR and Chunker, 10: M10 Dual Knowledge Pack Store

**Status:** ready-for-agent

- [ ] Running a Full-Auto end-to-end offline fixture build streams multiple sources strictly one at a time, asserts peak staging file count never exceeds 1 and ends at 0, produces a valid Dual-Format Knowledge Pack, and writes structured end-to-end events to root application runtime logs.
- [ ] Running in Review-Plan Mode pauses after generating the Acquisition Plan, respects operator exclusions upon resume, and skips excluded sources completely.
- [ ] Interrupting a build midway and running `resume` sweeps any orphan staged file, skips already-committed sources, and completes the remaining sources without duplication.
- [ ] Running `query` and `inspect` against the resulting Knowledge Pack returns ranked citations and accurate corpus/provenance summaries.
- [ ] Module passes its full offline end-to-end CLI acceptance test and clears the M01 quality gate.
