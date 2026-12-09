# RAG Forge

Self-bootstrapping, portable application that turns a natural-language research prompt into a dual-format, offline-queryable RAG Knowledge Pack while enforcing one-source-at-a-time disk hygiene.

## Language

**Knowledge Pack**:
A self-contained, relocatable topic directory pairing an embedded hybrid retrieval index with an AI-ready structured Markdown corpus, chunk ledger, and provenance manifest.
_Avoid_: database dump, vector store, archive

**Semantic Research Brief**:
The structured research strategy derived from an operator prompt, containing the canonical topic slug, subject taxonomy, the chosen Search Languages with native-language queries for each, inclusion criteria, and source budget.
_Avoid_: prompt summary, query list, job config

**Depth Profile**:
One of four named acquisition budgets (`Quick`: 15, `Standard`: 40, `Deep`: 100, `Mariana Deep`: 250) fixing how many sources a build commits to its Knowledge Pack. Each profile also plans half that number of Reserve Sources.
_Avoid_: crawl size, batch size, tier

**Primary Open Source**:
Any of the fourteen first-class public repositories, open APIs and free web-search services (including Wikipedia and Web Search) searched before consulting external user-configured endpoints.
_Avoid_: default scraper, free source, API provider

**Extended Source Endpoint**:
A user-configured external endpoint (a DOI portal, a search-driven index, a login-gated repository or any other pattern the operator defines), declared only in git-ignored runtime configuration and described by Selector Manifest entries, used to resolve content unavailable from Primary Open Sources. "Open-mirror" describes how content is resolved, through alternative endpoints or mirrors the operator defines, not what the endpoint is. With no endpoint address configured, the extended access layer is fully inactive.
_Avoid_: shadow library, hardcoded mirror, bypass site

**Selector Manifest**:
The versioned external catalog of DOM selectors that decouples web portal layout rules from application code. Each named block describes one page pattern; the shipped blocks are starting defaults the operator may replace, extend or remove.
_Avoid_: scraper rules, XPath config, DOM map

**Discovered Candidate**:
A raw, unverified bibliographic or web record returned by a Primary Open Source prior to canonical deduplication and semantic relevance ranking.
_Avoid_: search hit, document, source item

**Canonical Source Identity**:
The normalized unique identifier (preferring DOI, then ISBN, then arXiv identifier, then a normalized URL fingerprint excluding title, query string and fragment) used to merge duplicate candidates across providers and track resumable ingestion progress.
_Avoid_: primary key, record ID, dedup hash

**Acquisition Plan**:
The deduplicated, relevance-ranked, budgeted list of sources selected for ingestion, persisted so an operator can exclude entries in Review-Plan Mode or resume an interrupted build.
_Avoid_: download queue, crawl list, manifest

**Review-Plan Mode**:
The optional execution mode that pauses after discovery and ranking so the operator can inspect and uncheck unwanted sources before any file download starts.
_Avoid_: manual mode, dry run, preview mode

**Full-Auto Mode**:
The default execution mode that runs from natural-language prompt to finished Knowledge Pack without pausing between planning and ingestion.
_Avoid_: unattended mode, batch mode, autopilot

**Staged Artifact Lease**:
The exclusive single-slot temporary hold on one downloaded raw file during extraction, guaranteeing unconditional deletion on commit, rejection, timeout, or failure.
_Avoid_: temp file, download cache, buffer

**Integrity Verdict**:
The deterministic pass or rejection decision issued after verifying a staged artifact's file signature, completeness, size and readable text density, before the Topic Check and indexing.
_Avoid_: validation flag, quality score, health check

**Visible Browser Handoff**:
The controlled transition from headless browser automation to a visible operator window whenever an Extended Source Endpoint requires user sign-in or interactive human verification.
_Avoid_: CAPTCHA solver, manual override, stealth fallback

**Provenance Manifest**:
The machine-readable ledger inside a Knowledge Pack recording every committed, skipped, or rejected source along with its canonical identity, content hash, acquisition channel, and chunk inventory.
_Avoid_: audit log, metadata file, citation list

**Hybrid Retrieval**:
Combined full-text keyword relevance and dense semantic vector similarity merged via Reciprocal Rank Fusion over a Knowledge Pack's embedded index.
_Avoid_: vector search, full-text query, RAG lookup

**Dual Logging**:
Strict separation between per-module AI work logs (`modules/MNN_*/agent-logs/`, written only by coding agents) and root end-to-end application execution logs (`app-runtime-logs/`, written only by the running app).
_Avoid_: combined logs, debug output, telemetry dump

**Reserve Source**:
A ranked source held back beyond the Depth Profile budget and tried only when a primary source ends rejected, failed, unavailable or deferred.
_Avoid_: backup source, spare, extra

**Topic Check**:
The post-extraction comparison of a source's text with the Semantic Research Brief using the multilingual embedding model, rejecting off-topic sources in any language.
_Avoid_: keyword filter, relevance score, title match

**Deferred Handoff**:
A source that needs Visible Browser Handoff during a Full-Auto Mode build. It is recorded instead of blocking the build, and retried with the operator prompt by a later resume in Review-Plan Mode.
_Avoid_: skipped source, pending login, failed source

**Search Language**:
One of the 33 languages (ISO 639-1 codes) in which a build may write native-language queries. The Depth Profile caps how many one build uses; English and the prompt's language are always included.
_Avoid_: locale, translation target, UI language

**Web Search Backend**:
A free web-search service behind one seam (the keyless ddgs library, Tavily, Exa or a SearXNG server), tried in the configured order; a backend that runs out of free quota is skipped for the rest of the run.
_Avoid_: search engine API, scraper, crawler
