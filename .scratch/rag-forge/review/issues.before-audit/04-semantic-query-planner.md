# 04: M04 Semantic Query Planner

**What to build:** A semantic planning module that interprets an operator's natural-language prompt and chosen Depth Profile through the M03 language model port to generate a deterministic, validated Semantic Research Brief containing a sanitized canonical topic slug, subject taxonomy, multilingual search queries, inclusion/exclusion criteria, provider category weights, and exact target source budget.

**Blocked by:** 01: M01 Quality Gate and Workspace Guard, 02: M02 Runtime Config and Observability, 03: M03 LLM and Embedding Engine

**Status:** ready-for-agent

- [ ] Given any natural-language prompt (including accented or non-ASCII characters) and Depth Profile, the planner returns a strictly typed Semantic Research Brief with a filesystem-safe topic slug and budget matching the chosen Depth Profile.
- [ ] Generated search queries cover academic, book/archive, and community/web facets without duplicates or empty strings.
- [ ] Invalid or overly broad LLM drafts are deterministically repaired or rejected with actionable feedback rather than silently emitting empty query plans.
- [ ] Module passes its deterministic CLI acceptance test using the fake M03 adapter and clears the M01 quality gate.
