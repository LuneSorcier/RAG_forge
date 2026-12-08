# 05: M05 Primary Source Harvesters

**What to build:** A unified open-discovery module querying all thirteen prioritized Primary Open Sources (OpenAlex, Crossref, Semantic Scholar, Unpaywall, CORE, DOAJ, PubMed, arXiv, Open Library, Internet Archive, Stack Exchange, Reddit, and Web General) behind cohesive internal academic, book/archive, and community/web adapters, emitting normalized Discovered Candidate records with open-access URLs and bibliographic identifiers while degrading gracefully if any individual upstream provider times out or rate-limits.

**Blocked by:** 01: M01 Quality Gate and Workspace Guard, 02: M02 Runtime Config and Observability, 04: M04 Semantic Query Planner

**Status:** ready-for-agent

- [ ] All thirteen Primary Open Source adapters accept a Semantic Research Brief and normalize provider-specific payloads into typed Discovered Candidate records carrying available DOI, ISBN, arXiv ID, open PDF/text URL, title, authors, year, and provider provenance.
- [ ] A timeout, HTTP 429, or HTTP 5xx failure from one or more providers logs a structured warning and returns candidates from all healthy providers without aborting the harvest.
- [ ] Deterministic offline acceptance tests replay recorded fixture responses for every provider group and verify complete normalized candidate output with zero live network access.
- [ ] Module stays strictly decoupled from M03 AI inference and clears the M01 quality gate.
