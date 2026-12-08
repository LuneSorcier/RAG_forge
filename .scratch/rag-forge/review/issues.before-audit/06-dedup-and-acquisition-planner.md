# 06: M06 Dedup and Acquisition Planner

**What to build:** A canonical deduplication, semantic relevance ranking, and Review-Plan persistence module that collapses duplicate Discovered Candidates across providers using Canonical Source Identity (DOI, ISBN, arXiv ID, or normalized URL and title fingerprint), ranks unique sources via M03 embedding similarity and LLM relevance scoring against the Semantic Research Brief, trims to the Depth Profile budget, and persists an editable Acquisition Plan so operators in Review-Plan Mode can uncheck unwanted sources before downloading starts.

**Blocked by:** 01: M01 Quality Gate and Workspace Guard, 02: M02 Runtime Config and Observability, 03: M03 LLM and Embedding Engine, 04: M04 Semantic Query Planner, 05: M05 Primary Source Harvesters

**Status:** ready-for-agent

- [ ] Duplicate candidates sharing a DOI, ISBN, arXiv identifier, or normalized URL/title merge into one entry while preserving all alternate open download URLs in priority order.
- [ ] Ranked entries respect the selected Depth Profile cap and include transparent relevance scores and rationale metadata.
- [ ] Persisting and reloading an Acquisition Plan preserves operator toggle states (included vs. unchecked) for Review-Plan Mode and crash-resumable execution.
- [ ] Module passes its deterministic offline CLI acceptance test and clears the M01 quality gate.
