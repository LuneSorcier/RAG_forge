# RAG_forge Forensic Audit & Improvement Report

**Case Study:** Sociocracy Knowledge Pack (`tudo-sobre-sociocracia-e-estudos-de-implementacao-projeto-de-implementac`)  
**Date:** 2026-12-21  
**Evidence Sources:**
- Build screenshot & pack artifacts (`acquisition_plan.json`, `source_provenance_manifest.json`, `index.sqlite`)
- Live runtime log (`app-runtime-logs/2026-12-21/20261221T165838Z-web-6add.jsonl`, 2,820 events, 1h 39m build)
- Full source-code audit of `RAG_forge` (`modules/M02`–`M17`, `config/runtime_config*.yaml`)
- Architectural synthesis of 40+ primary sources mined from your Knowledge Pack: `knowledge-bases/what-are-the-best-internet-content-source-scrapers-and-what-do-they-do-w` (*Architecture and Logic of Web Content Scrapers and Search Intent Engines*, 100 sources)

---

## 1. Executive Summary

Your disappointment is completely justified. In a **1 hour 39 minute** `Mariana Deep` build (budget: **250 primary + 125 reserve sources**) about **Sociocracy**, `RAG_forge` failed to discover, search for, or even list **a single canonical book on Sociocracy**—not *Many Voices One Song: Shared Power with Sociocracy* (Ted J. Rau & Jerry Koch-Gonzalez), not *We the People: Consenting to a Deeper Democracy* (John Buck & Sharon Villines), not *Sociocracy: The Organization of Decision-Making* (Gerard Endenburg), and not *The Sociocracy 3.0 Practical Guide*.

Worse, the final Knowledge Pack suffered a **catastrophic topical collapse**:

| Metric | Expected (`Mariana Deep`) | Actual Outcome |
|---|---:|---:|
| Planned sources | Up to 375 (250 primary + 125 reserve) | **75** (0 reserve) |
| Committed sources | Up to 250 relevant sources | **36** |
| Sources actually about Sociocracy / consent governance | Majority | **Only 6 of 75 planned; only 4 of 36 saved (~11%)** |
| Off-topic garbage saved (Chinese histology/hydraulics/green finance, Saudi fiscal governance, Indonesian COBIT IT, Amharic immigration, etc.) | ~0% | **32 of 36 saved (~89%)** |
| Sources in **Portuguese (`pt`, your prompt language)** or **Dutch (`nl`, birthplace of Sociocracy)** or `de`/`fr`/`es` | Substantial | **0** (`pt: 0`, `nl: 0`, `de: 0`, `fr: 0`, `es: 0`) |
| Canonical Sociocracy books discovered or listed | *Many Voices One Song*, *We the People*, Endenburg, etc. | **0** (and **0 books out of 100** even in your healthy Scrapers KB!) |
| Genuine Sociocracy paper falsely rejected | 0 | **1** (*Does Sociocracy Support Student Voice?*, rejected as `REJECTED_OFF_TOPIC`) |

This was **not** a single unlucky search—it was a **10-bug chain reaction** across planning (`M05`), harvesting (`M06`–`M09`), LLM rate-limit handling (`M03`), ranking (`M10`), extraction (`M11`–`M13`), topic gating (`M15`), bibliography/storage (`M14`), and UI defaults/visibility (`M17`).

Crucially, your own **Scrapers & Search Intent Engines Knowledge Pack** already contains the exact research benchmarks and modern search/scraping architectures needed to fix every single one of these structural weaknesses.

---

## 2. Forensic Reconstruction of the Sociocracy Run (2026-12-21)

### 2.1 End-to-End Failure Cascade

```mermaid
flowchart TD
    A["1. Web UI (M17)<br/>All 33 languages pre-ticked + Mariana Deep"] --> B["2. Query Planner (M05)<br/>No canonical book/author discovery;<br/>hallucinated book titles; broken zh/ar/vi/hi/el translations"]
    B --> C["3. Sequential Harvest (M06-M09, 25 min)<br/>OpenLibrary: 3 hits, 0 URLs (missing 'ia' field)<br/>Internet Archive: 0 hits (unranked scrape API + 8-word AND)<br/>Wikipedia: CRASHED on th.wikipedia -> lost 22 langs (0 hits)<br/>Semantic Scholar: 429 (0 hits); DDGS: 56 failures"]
    C --> D["4. Pre-Ranking OA Enrichment (M10, 16m 46s)<br/>Enriched 750 unranked sources BEFORE LLM scoring"]
    D --> E["5. LLM Scoring Crash (M03 + M10)<br/>17 batches (170 items) succeeded;<br/>Batch 18 hit Gemini 429 -> 0.3s backoff failed -> THREW AWAY ALL 170 SCORES"]
    E --> F["6. Broken Lexical Anchor Filter (M10)<br/>Dropped 1-word 'Sociocracy'; penalized ALL Latin langs (en/pt/nl/de/fr/es) x0.45;<br/>EXEMPTED all non-Latin scripts (zh/ar/ru/uk/am/hi/th)"]
    F --> G["7. Acquisition & Topic Gate (M11-M15, 56 min)<br/>Telegram: 27/28 failed on 7-9s FloodWait;<br/>OSF HTML rejected (no JS render);<br/>5-chunk E5 gate (0.50 floor) rejected real Sociocracy paper (0.4858)<br/>while committing Chinese hydraulics & green finance"]
```

### 2.2 Timeline & Provider-by-Provider Harvest Autopsy

From `app-runtime-logs/2026-12-21/20261221T165838Z-web-6add.jsonl` (`17:11:28Z`–`18:50:34Z`):

| Stage / Provider | Duration | Candidates | Survived to Plan (75) | What Actually Happened |
|---|---:|---:|---:|---|
| **M05 Plan (`gemini-3.5-flash-lite`)** | 0m 25s | 33 lang sets | — | Generated 99 long keyword-salad queries, 0 canonical books/authors, repaired Latin (`la`), produced garbled translations (`社会okratia`, `Οργανوسκηματισμός`). |
| `openalex` | 1m 42s | 213 | 20 | Returned mostly generic public administration/governance papers from over-broad queries. |
| `crossref` | 4m 02s | 330 | 32 | Does not filter by language; flooded results with Chinese/Arabic/Russian/Ukrainian papers matching "organizational design" & "public governance". |
| `semantic_scholar` | 0m 16s | **0** | 0 | No API key → immediate HTTP `429` after 3 retries (`status: rate_limited`). |
| `pubmed` | 1m 38s | **0** | 0 | Blindly sent 99 queries to a biomedical database for a governance topic. |
| `arxiv` | 0m 03s | 10 | 1 | Only supports `en`; malformed `all:<multi-word>` query; 1 off-topic paper survived (later rejected). |
| `core` | 0m 00s | **0** | 0 | `skipped_unconfigured` (missing API key). |
| `doaj` | 1m 39s | 10 | 1 | 99 sequential requests across 33 languages; only 1 off-topic health-IT paper survived (later rejected). |
| `open_library` | 1m 39s | **3** | **0** | 99 requests; `with_isbn_count: 0`, **`with_open_url_count: 0`** (missing `ia` field bug + 8-word AND queries). |
| `internet_archive` | 1m 46s | **0** | **0** | 99 requests against unranked `/services/search/v1/scrape` with 8-word AND queries. |
| `stack_exchange` | 0m 23s | **0** | 0 | Hardcoded to tech sites (`stackoverflow`, `datascience`, `stats`, `ai`). |
| `reddit` | 0m 00s | **0** | 0 | `skipped_unconfigured` (missing credentials). |
| `wikipedia` | 0m 55s | **0** | **0** | **Succeeded on 22 languages** (`en`, `pt`, `es`, `fr`, `de`, `nl`, ...), then crashed on `th.wikipedia.org` (`"wikipedia payload field 'query' is not an object"`), **discarding all 22 languages**. |
| `web_search` (`ddgs` only) | 11m 00s | 277 | 21 | Only `ddgs` active (no Tavily/Exa/SearXNG); suffered **56 `backend_query_failed` errors** (`ProviderResponseInvalid` / `ProviderTimeout`). |
| **M10 Enrich + Rank** | **17m 38s** | 843 → 810 unique | **75** | Spent **16m 46s** enriching 750 unranked sources with Unpaywall/OpenAlex, then scored 17 LLM batches before Batch 18 hit `429`, **discarding all 170 LLM verdicts** and triggering `embedding_only` + broken lexical anchor. |
| **M11–M15 Acquire & Store** | **55m 53s** | 75 planned | **36 saved** | 12 `rejected` (`REJECTED_OFF_TOPIC`), 12 `skipped_unavailable`, 15 `failed` (403/404/TLS/timeout); Telegram fallback failed over **27 of 28 times** (`FloodWait 6–9s`). |

### 2.3 Language & Topicality Autopsy of the 75 Planned Sources

- **Language distribution in `acquisition_plan.json`:**  
  `zh: 16`, `ar: 13`, `en: 9`, `ru: 7`, `id: 6`, `uk: 6`, `ja: 4`, `am: 3`, `hi: 2`, `el: 2`, `ko: 2`, `th: 2`, `ro: 1`, `bn: 1`, `tl: 1`.  
  **Missing completely (`0` sources):** `pt`, `nl`, `de`, `fr`, `es`, `it`, `pl`, `tr`.
- **The ONLY 6 genuinely Sociocracy-related items out of 75** (plus 2 Indonesian false positives on Neo & Chen's Singapore *"Dynamic Governance"* framework):
  1. Rank 15 (`ja`, `web_search`) — *ソシオクラシー意思決定とは？異議なし＝前進の同意型プロセス* → **committed**
  2. Rank 22 (`en`, `openalex`) — *A novel governance framework for transformative science–policy–society interfaces: What can sociocracy offer?* → **committed**
  3. Rank 32 (`en`, `crossref`) — *From openness to integration: the role of vulnerability in consent-based decision-making* → **failed** (HTTP 403 + Telegram FloodWait)
  4. Rank 34 (`en`, `openalex`) — *Sociocracy as a Human-Centered School Organization Model* → **committed**
  5. Rank 67 (`tl`, `web_search`) — *PARTICIPATION IN SOCIOCRATIC ORGANIZATIONS – RELEVANCE AND ...* (actually English, mis-tagged `tl`) → **committed**
  6. Rank 70 (`en`, `openalex`) — *Does Sociocracy Support Student Voice? Student Perceptions of a Student Council Using Sociocracy in a Public School* → **`rejected` (`REJECTED_OFF_TOPIC`, score `0.4858 < 0.50`)**
- **Examples of completely unrelated papers COMMITTED into your Sociocracy Knowledge Pack:**
  - *绿色金融对碳排放水平的影响研究* — Green finance impact on carbon emissions (`zh`, Rank 17)
  - *市政工程施工组织设计* — Municipal engineering construction organization design (`zh`, Rank 48)
  - *水利工程施工组织设计的优化策略探析* — Hydraulic engineering construction organization design (`zh`, Rank 61)
  - *“政府会计制度”的实施对行政事业单位的促进及影响* — Government accounting system (`zh`, Rank 69)
  - *Perancangan Model Tata Kelola Teknologi Informasi Berbasis COBIT Pada Sektor Publik* — COBIT IT governance (`id`, Rank 59)
  - *የኢሚግሬሽን ስራ ማስተካከያ...* — Ethiopian immigration administrative reform (`am`, Rank 55)
  - *基于单个组织或器官的组织学实验项目设计及实施* — **Histology** experiment on a single biological tissue/organ (`zh`, Rank 13; failed HTTP, only reason it wasn't saved!)

---

## 3. Root-Cause Analysis: What Is Wrong with `RAG_forge`

Every failure below was verified directly in the `RAG_forge` source code.

### RC-1 (Critical): Zero Entity / Canonical Work Discovery — "Strings, Not Things"
- **Where:** `modules/M05_semantic_query_planner/src/m05_query_planner/prompts.py` (lines 5–31), `contracts.py` (lines 110–150)
- **What is wrong:** `BRIEF_SYSTEM_PROMPT` never asks the LLM to identify **foundational/canonical books**, **seminal authors** (e.g., Gerard Endenburg, Kees Boeke, Ted J. Rau, Jerry Koch-Gonzalez, John Buck, Sharon Villines), **canonical organizations/hubs** (`sociocracyforall.org`, `thesociocracygroup.com`, `sociocracy30.org`), or **mandatory topic anchors**.
- Instead, it asks for 3 rigid categories (`academic_queries`, `book_queries`, `web_queries`) with long multi-facet phrasing. For your Sociocracy prompt, `gemini-3.5-flash-lite` produced:
  - **Over-constrained 7–9 word queries** (`"Sociocracy and Dynamic Governance in Public Sector Organizations"`) that match 0 books in Open Library/Internet Archive.
  - **Hallucinated fake book titles** (`"Implementing Governance Innovations: A Handbook on Sociocracy"`).
  - **Queries that completely omit the core topic "Sociocracy"** (`"Organizational Design for Collective Intelligence and Consent"`, `"Consent-based decision making organizational design empirical evaluation"`).
  - **Broad unrelated `core_themes`** (`"Implementation Science"` [a medical/healthcare research discipline], `"Organizational Design"`, `"Public Sector Governance"`).

### RC-2 (Critical): Broken Book & Archive Harvesters (`M08`)
Even in your healthy Scrapers Knowledge Pack (`ranking_mode: embedding_plus_llm`, 100 committed sources), **`source_kind == "book"` was 0 out of 100**! Book discovery is structurally broken in three ways:
1. **`OpenLibraryProvider` missing `"ia"` field bug:** In `modules/M08_book_archive_harvesters/src/m08_books_archives/providers_open_library.py` (lines 31–33 vs. line 69):
   - `OPEN_LIBRARY_FIELDS` requests `"key,title,subtitle,author_name,first_publish_year,isbn,language,ebook_access,first_sentence"` — **omitting `"ia"`**!
   - Yet `_valid_ia_ids()` on line 69 reads `document.get("ia")` to construct Archive.org PDF/details links! As a result, `OpenLibraryProvider` **ALWAYS returns `open_download_urls = ()`** (confirmed in log: `with_open_url_count: 0`).
2. **Strict Solr AND query + language filter kills book recall:** Line 42 sends `q=(Sociocracy and Dynamic Governance in Public Sector Organizations) language:eng`. Open Library's Solr parser implicitly ANDs every token; a book titled *Many Voices One Song: Shared Power with Sociocracy* lacks "Dynamic", "Governance", "Public", "Sector", and "Organizations", so it returns **0 hits**.
3. **`InternetArchiveProvider` uses the unranked Scrape API with 8-word AND queries:** In `modules/M08_book_archive_harvesters/src/m08_books_archives/providers_internet_archive.py` (lines 33, 47–54), it queries `/services/search/v1/scrape` (Internet Archive's bulk-dump endpoint, which **does not sort by relevance**, unlike `/advancedsearch.php`) using `({8-word hallucinated title}) AND mediatype:texts AND language:(eng OR English)` → **0 candidates across 99 HTTP requests**.
4. **No dedicated book/bibliographic catalogs:** `RAG_forge` does not query **Google Books API**, **DOAB (Directory of Open Access Books)**, **OAPEN**, **OpenAlex `filter=type:book` sorted by `cited_by_count:desc`**, **Wikidata**, or **Wikipedia "Further reading" / References**—the exact places where *Many Voices One Song* is canonically indexed.

### RC-3 (Critical): All-or-Nothing LLM Scoring Crash + 0.3s Retry Backoff (`M03` & `M10`)
- **Where:** `modules/M03_llm_gateway/src/m03_llm_gateway/transport.py` (lines 15–17), `openai_gateway.py` (lines 196–250), `modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/planner.py` (lines 84–108), `scoring.py` (lines 130–152)
- **What is wrong:**
  1. **Enriching BEFORE filtering:** `planner.py` runs `_enrich_shortlist` (Unpaywall + OpenAlex DOI lookups) on all `250 × 3 = 750` unranked candidates *before* LLM scoring—burning **16 minutes 46 seconds** enriching garbage papers before deciding whether to keep them!
  2. **0.3-second total backoff on HTTP 429:** `transport.py` hardcodes `MAX_TRANSIENT_RETRIES = 2` and `TRANSIENT_BACKOFF_SECONDS = 0.1` (and ignores the HTTP `Retry-After` header!). When Gemini returned HTTP `429` (requests-per-minute quota) on Batch 18 (`batch_start: 170`), `M03` slept `0.1s`, retried, slept `0.2s`, retried, and immediately gave up after **0.3 seconds**!
  3. **All-or-nothing verdict discard:** When Batch 18 raised `LlmUnavailable`, `score_with_llm()` (`scoring.py` line 149) executed **`return None`**, throwing away all **170 candidates already scored** in Batches 1–17 and forcing the entire build into `embedding_only` mode (with `AcquisitionPlan._check_ranking_mode` strictly forbidding mixed LLM/embedding plans!).

### RC-4 (Catastrophic): Asymmetric Lexical Anchor Bug Massacred Every Latin-Script Language (`M10`)
- **Where:** `modules/M10_dedup_and_acquisition_planner/src/m10_acquisition_planner/selection.py` (lines 62–134)
- **What happened when `ranking_mode` fell back to `embedding_only`:**
  1. `_extract_anchors(anchor_texts)` builds `phrases` ONLY from contiguous runs of `>= 2` tokens (`MIN_MULTI_TOKEN_MATCH = 2`). Therefore, the **single-word core topic `"Sociocracy"` was silently discarded from `phrases`**, leaving ONLY English multi-word phrases: `("dynamic", "governance")`, `("implementation", "science")`, `("organizational", "design")`, `("public", "sector", "governance")`, `("consent", "decision", "making")`, and the 5-word `canonical_title`.
  2. In `_passes_lexical_anchor()` (line 103):
     ```python
     if not anchor_tokens or anchor_is_latin != _has_latin_letters(candidate_text):
         return True
     ```
     - **Every non-Latin candidate** (`zh`, `ar`, `ru`, `uk`, `am`, `hi`, `th`, `ko`, `ja`, `el`, `bn`) has `_has_latin_letters == False` while `anchor_is_latin == True` → **automatic `return True` (ZERO penalty!)** AND got a free score boost from `max(default_cosine, localized_cosine)` against corrupted native queries!
     - **Every Latin-script candidate** (`en`, `pt`, `nl`, `de`, `fr`, `es`, `it`, `pl`, `tr`, `ro`, `hu`) has `_has_latin_letters == True` → forced to match one of those **English-only multi-word phrases**!
       - Any English book/paper about *"Sociocracy"* without `"dynamic governance"` or `"organizational design"` was **penalized by 55% (`× 0.45`)**, collapsing below `fallback_min_semantic_score = 0.50`!
       - **100% of Portuguese, Dutch, German, French, Spanish, Italian, Polish, and Turkish candidates** (whose native text cannot contain English multi-word phrases!) were **penalized by 55% and wiped out**!
       - Only Indonesian papers that happened to include `(DYNAMIC GOVERNANCE)` in English parentheses in their title survived!

### RC-5 (Severe): 33-Language Explosion, Untrusted Translations & Polysemy Poisoning (`M05` & `M17`)
- **Where:** `config/runtime_config.example.yaml` (lines 11–50), `modules/M17_local_web_ui/src/m17_web_ui/static/build.js` (lines 125–139), `modules/M05_semantic_query_planner/src/m05_query_planner/queries.py` (lines 82–86)
- **What is wrong:**
  - The Web UI pre-checks **all 33 languages** (including Latin `la`, Yoruba `yo`, Hausa `ha`, Amharic `am`, Uzbek `uz`, Swahili `sw`, Tagalog `tl`) by default, and `Mariana Deep` sets `languages_per_profile.mariana_deep = 33`.
  - Asking a lightweight model (`gemini-3.5-flash-lite`) to translate a specialized governance concept into 33 languages in a single JSON call produced severe **hallucinations, mojibake, and polysemous drift**:
    - `zh`: `"社会okratia"` (mixed Han+Latin gibberish, passed `_has_required_script` because line 85 uses `any(...)`!), plus `"组织设计"` where `组织` means both *organization* and *biological tissue* (histology!) and *construction organization* (hydraulics/municipal engineering!).
    - `ar`: `"الحوكمة الاجتماعية"` = generic *Social Governance* (13 unrelated Arab governance/ESG articles).
    - `vi`: `"Xã hội học"` = *Sociology* (completely wrong discipline).
    - `hi`: `"सामाजिक शासन"` = generic *Social Governance*.
    - `id`: `"tata kelola dinamis"` = Neo & Chen's *Dynamic Governance* (Singapore public administration, unrelated to Sociocracy).
    - `el`: `"οργαν organisational design"` and `"Οργανوسκηματισμός"` (corrupted Arabic characters inside Greek!).

### RC-6 (Severe): Single-Query Provider Crashes, Sequential Bottleneck & Blind Provider Routing (`M06`, `M07`, `M09`)
- **Where:** `modules/M06_harvest_core/src/m06_harvest_core/harvest.py` (lines 88–97), `modules/M09_community_web_harvesters/src/m09_community_web/providers_wikipedia.py` (lines 44–49, 113–164), `providers_stack_exchange.py`, `modules/M07_scholarly_harvesters/src/m07_scholarly/providers_pubmed.py`, `providers_arxiv.py` (line 150)
- **What is wrong:**
  1. **No per-language/per-query isolation inside providers:** `WikipediaProvider.search()` successfully fetched **66 requests across 22 languages** (`en`, `pt`, `nl`, `de`, `fr`, `es`, ...), hit one malformed/error JSON payload on `th.wikipedia.org`, raised `ProviderResponseInvalid`, and `run_provider_isolated()` **discarded ALL 22 languages of Wikipedia results (`candidate_count: 0`)**! The exact same all-or-nothing loop exists in `OpenAlex`, `Crossref`, `OpenLibrary`, `InternetArchive`, `DOAJ`, and `SemanticScholar`.
  2. **Wikipedia fed the wrong queries:** `_wikipedia_terms()` sends 8-word `academic_queries` to MediaWiki `list=search` (implicit AND) instead of searching concise entity/concept titles (e.g., `"Sociocracy"`, `"Gerard Endenburg"`, `"Many Voices One Song"`).
  3. **No domain-aware provider routing:** `PubMedProvider` spent 1m 38s sending 99 biomedical queries (`0` hits) for a governance topic; `StackExchangeProvider` only searches hardcoded CS/AI sites (`stackoverflow`, `datascience`, `stats`, `ai`); `ArxivProvider` sends `all:term1 term2 ...` without quoting/boolean operators.
  4. **Strictly sequential harvesting:** `run_harvest()` runs all 13 providers one by one (`for provider in providers:`), turning 33 languages × 1s host spacing into **25 minutes** of wall-clock latency.
  5. **Fragile free web search:** With Tavily/Exa/SearXNG unconfigured, `web_search` relies exclusively on `ddgs`, which failed **56 times** in 11 minutes.

### RC-7 (Severe): Uncalibrated 5-Chunk Bi-Encoder Topic Gate (`M15` & `M04`)
- **Where:** `modules/M15_pipeline_orchestrator/src/m15_pipeline/source_runner.py` (lines 253–286), `topic_check.py` (lines 11–103), `modules/M04_embedding_engine/src/m04_embeddings/vectors.py` (lines 32–33)
- **What is wrong:**
  - Because `llm_score` was `None`, `_topic_threshold()` jumped from `0.30` to `0.50` (`fallback_min_topic_similarity`).
  - `topic_check.py` samples only **5 evenly-spaced chunks** (`TOPIC_SAMPLE_COUNT = 5`), averages the top 2, and compares against `intfloat/multilingual-e5-small` (384-dim) rescaled with a steep `cosine_floor = 0.70` (`(cos - 0.70) / 0.30`).
  - Because `topic_query_text` was diluted by `"Implementation Science"`, `"Organizational Design"`, and `"Public Sector Governance"`, a genuine Sociocracy paper (*Does Sociocracy Support Student Voice?*) scored **`0.4858`** and was **rejected as `REJECTED_OFF_TOPIC`**, while Chinese hydraulic engineering (`组织设计`) matched the corrupted `localized_topic_queries["zh"]` and passed!

### RC-8 (High): Telegram FloodWait Bug (27/28 Failed) & Missing JS Rendering Tier (`M12`, `M11`, `M13`)
- **Where:** `modules/M12_extended_access_adapter/src/m12_extended_access/telegram/client.py` (line 48), `polling.py` (lines 135–157, 206–218); `modules/M11_staging_guard_and_downloader/src/m11_staging_guard/downloader.py`; `modules/M13_content_extractor_ocr_and_chunker/src/m13_content_extractor/html_extract.py`
- **What is wrong:**
  1. **Telegram FloodWait failover bug:** `TelethonClientBridge` sets `flood_sleep_threshold=0` (disabling Telethon's built-in sleep on short waits), while `poll_reply()` polls `client.get_messages()` every **`0.5s`** **without** wrapping the call in `call_with_flood_retry()`! Every short `7–9s` FloodWait escaped `poll_reply()`, got caught as a target failover in `adapters/telegram_docs.py`, and killed **27 of 28** Telegram fallback attempts.
  2. **No Tier-2 JavaScript rendering fallback:** `M11` uses static `httpx` only. Modern SPA/JS scholarly repositories (e.g., OSF Preprints `doi:10.31235/osf.io/mj6u5_v1` in this run) returned empty shells (`REJECTED_EMPTY_OR_STUB: "no readable text (the page may need JavaScript)"`) even though Chromium/Playwright is already provisioned in `.runtime/ms-playwright/`.
  3. **Single-extractor HTML pipeline:** `M13/html_extract.py` relies solely on `trafilatura` + `markdownify`, which drops content on non-article layouts (forums, book/catalog pages, multi-section org hubs like `sociocracyforall.org`).

### RC-9 (High): No "Canonical Bibliography / Reading List" Channel & No Manual File Import (`M14`, `M15`, `M17`)
- **Where:** `modules/M14_knowledge_pack_store/`, `modules/M15_pipeline_orchestrator/`, `modules/M17_local_web_ui/src/m17_web_ui/routes.py`
- **What is wrong:**
  - Directly echoing your core concern: *"even that it reject the extraction, because I don't know where to find the book, I think it must be there listed."*
  - Today, `RAG_forge` treats **discovery** and **downloadable full-text extraction** as one tightly coupled pass. Copyrighted seminal books (like *Many Voices One Song*) that have no open PDF link either never appear in the plan or get dumped into a flat red `skipped_unavailable` log line with zero metadata on **why it matters**, **its ISBN/authors/year**, or **where to find/borrow/buy it**.
  - Furthermore, once you *do* locate a book PDF/EPUB yourself (or buy/borrow it), `RAG_forge` provides **no "Import Local Document (PDF/EPUB/MD)"** endpoint in `M17` to attach it into an existing Knowledge Pack.

### RC-10 (Medium): Silent Degradation & Zero Build Diagnostics in the Web UI (`M17`)
- **Where:** `modules/M17_local_web_ui/src/m17_web_ui/static/build.js` & `build_views.js`
- **What is wrong:** The Build page showed `Finished: partial_with_errors. Saved 36 of 75 sources.` with **zero indication** that: (a) LLM ranking crashed at Batch 18 and fell back to `embedding_only`; (b) Wikipedia crashed with 0 results; (c) Open Library returned only 3 books with 0 URLs; (d) Semantic Scholar was 429'd; (e) Telegram failed 27/28 times; or (f) why each `rejected` source failed.

---

## 4. What Your Scrapers & Search-Intent Knowledge Base Teaches Us

Your own Knowledge Pack (`what-are-the-best-internet-content-source-scrapers-and-what-do-they-do-w`) provides rigorous, benchmarked answers to almost every failure above. Below is the direct mapping from those sources to `RAG_forge`:

### 4.1 Search Intent, Entity Discovery & Canonical Source Delivery

| Principle from Your KB | Source(s) in Your KB | Direct Application to `RAG_forge` |
|---|---|---|
| **"Strings to Things" (Entity-First Understanding & Salience)** | `how-search-engines-understand-content-fr-6b7f2933.md` (*How Search Engines Understand Content: From Words to Entities*), `o-papel-da-identidade-semantica-do-conce-f17cf5f2.md`, `sistemas-de-recuperacao-da-informacao-e--78c6144a.md` | Replace pure keyword strings with an **Entity & Canonical Work Graph** in `M05`: identify the core concept (`Sociocracy`), its canonical books (*Many Voices One Song*, *We the People*, *Sociocracy: The Organization of Decision-Making*), founders/authors (Gerard Endenburg, Kees Boeke, Ted Rau, Jerry Koch-Gonzalez, John Buck), and authoritative org hubs before generating queries. Combining semantic entity extraction with text retrieval improved MAP by **+3.5pp** (Corcoglioniti et al.). |
| **GASEO Non-Substitution Principle (Dual-Channel Delivery)** | `gaseo-the-first-integrated-intent-driven-d59d75d4.md` (*GASEO: Intent-Driven Dual-Channel Architecture*), `how-ai-is-reshaping-search-intent-what-2-9d69932b.md` | Decouple the **Indexed Corpus Channel** (extracted full-text chunks) from the **Canonical Resource / Bibliography Channel** (authoritative books, papers, official sites, ISBNs, DOIs, WorldCat/Open Library/publisher URLs). Under GASEO's Non-Substitution Principle, failed extraction must *never* erase a canonical primary source from the user's resource list. |
| **Query Fan-Out & Multi-Hop Decomposition** | `how-search-engines-understand-content-fr-6b7f2933.md`, `semanticheskiy-poisk-kak-poiskovye-siste-c0f19dab.md`, `domain-specific-information-retrieval-ad8e8a06.md` (*Domain-specific information retrieval*, Verberne et al., 2026) | Complex research prompts have multiple facets (Wildemuth et al., 2014). Instead of stuffing all facets into one 9-word AND query (which kills recall to 0), fan out into **short, targeted sub-queries** across orthogonal facets: (1) core entity/definition, (2) seminal books/authors, (3) government/public-sector case studies, (4) critiques/adaptations—then fuse clauses via **rank fusion** (Scells et al., 2020). |
| **Citation Chaining ("Snowballing") & Spoke-and-Hub Discovery** | `domain-specific-information-retrieval-ad8e8a06.md`, `oltre-i-termini-dell-information-retriev-7cb4b7fa.md`, `recherche-d-information-sur-le-web-riw-e-8196f56e.md`, `sistemas-de-recuperacao-da-informacao-e--78c6144a.md` | Hagen et al. (2016) proved **citation chaining + keyword search + related articles** beats any single search strategy. Following 1-hop references from Wikipedia's `Sociocracy` article, OpenAlex `referenced_works`, and top papers automatically surfaces *Many Voices One Song*, *We the People*, and Gerard Endenburg by citation frequency—even if the LLM never knew them! |
| **Explicit Polysemy Suppression & Expansion Caps** | `yandeks-poiskovaya-sistema-3e5b4396.md`, `enrichissement-de-requetes-et-visualisat-6d317dd2.md` (*QUEXME*), `feedback-de-relevancia-orientado-a-termo-edb53cf7.md` (*FROT*), `actes-de-l-atelier-recherche-d-informati-f10ed6cc.md` (*WETLM-α*, SKOS `Polysem`), `universal-semantic-annotator-the-first-u-af6b6879.md` (*USeA*) | **Never** blindly expand or loosely translate domain-specific terms (`Sociocracy`, `Dynamic Governance`). Cap expansion at **4–5 concepts** (Gómez Carpio), keep an **exact-match anchor** (`WETLM-α`, $\alpha = 0.45$, similarity floor $T = 0.7$), suppress expansion on proper nouns/technical compounds (Yandex), and validate vocabulary against real catalogs so LLMs cannot hallucinate fake terms or book titles (Wang et al., 2023b). |
| **Native Multilingual Encoders Beat Fragile Machine Translation** | `une-approche-basee-sur-des-transformers--80e69e6f.md` (Yamoun, 2025), `what-users-see-structures-in-search-engi-ef37fcb0.md` | Native multilingual transformers beat translate-then-classify by **+6.79pp** on non-English web pages (`91.17%` vs `84.38%`), because translation injects noise and misses mixed-language pages. Do **not** blindly generate 33 translated queries; prioritize the 3–6 highest-literature languages for the topic and verify each language's core term against Wikidata/Wikipedia interlanguage links (`en:Sociocracy` → `pt:Sociocracia`, `nl:Sociocratie`, `de:Soziokratie`, `fr:Sociocratie`, `es:Sociocracia`, `ja:ソシオクラシー`)—zero hallucinated `"社会okratia"`! |
| **Hybrid Stage-1 + Cross-Encoder / Setwise LLM Stage-2 Reranking & Passage Aggregation** | `domain-specific-information-retrieval-ad8e8a06.md`, `how-search-engines-understand-content-fr-6b7f2933.md`, `semanticheskiy-poisk-09e091c8.md` | Pure dense bi-encoders (`e5-small`) blur rare domain terms and lose to BM25 on niche topics; sampling only 5 chunks truncates long papers. Combine **BM25 + dense bi-encoder (RRF)** in Stage 1, then rerank candidates with a **local cross-encoder** (zero rate-limit risk!) or **Setwise / optimized Pointwise LLM reranker** (Zhuang et al., 2024b; Sun et al., 2025), and evaluate **all/windowed passages** (`VRRF` / MaxSim) rather than 5 arbitrary chunks. |

### 4.2 Content Extraction, Scientific Repositories & Pipeline Resilience

| Principle from Your KB | Source(s) in Your KB | Direct Application to `RAG_forge` |
|---|---|---|
| **Multi-Type HTML Extraction (Why Vanilla Trafilatura Alone Fails)** | `wcxb-a-multi-type-web-content-extraction-cbbfd631.md` (*WCXB*, Foley 2026), `trafilatura-a-web-scraping-library-and-c-506c8c8e.md`, `blu-werp-web-extraction-and-refinement-p-d4e53923.md` | WCXB (2,008 pages across 7 page types) shows `Trafilatura` excels on **articles (0.924 F1)** but collapses on **forums (0.575)**, **collections/book catalogs (0.518)**, **listings (0.550)**, **products (0.562)**, and **JS SPAs**. By contrast, **`rs-trafilatura`** (XGBoost page-type router) hits **0.903 Test F1 at 44 ms/page** (Forums 0.792, Collections 0.713, Docs 0.931), while `jusText` won Blu-WERP's pretraining ablation. Adopting page-type-aware extraction + `JSON-LD` extraction recovers book/catalog/org-hub pages. |
| **Metadata Preservation During Preprocessing (`dom-distillation-markdown`)** | `web-scraping-e-llm-confronto-di-metodolo-e7ef2341.md` (*SWEET Benchmark*, Amella 2026), `next-eval-next-evaluation-of-traditional-88f5559e.md` (*NEXT-EVAL*) | SWEET proved over-aggressive neural strippers (`MinerU-HTML`) drop `<title>` and Open Graph tags, causing 18.3% date hallucination, whereas **`dom-distillation-markdown`** compresses HTML by **99.59%** while keeping metadata and reaching **0.967 F1** at `$0.0001–$0.0009/doc` (with automatic fallback to `basic-cleanup` under DOM mutation). `NEXT-EVAL` showed flat XPath JSON achieves **0.957 F1 / 3% hallucination** vs. 91% hallucination on slimmed HTML. |
| **Tiered Fetching: API → Lightweight HTTP → Headless Browser (`Playwright` / `Crawl4AI`)** | `apis-e-webcrawlers-lumina-5910f911.md`, `how-to-build-a-web-crawler-from-scratch--93df249d.md`, `servisy-dlya-veb-skreypinga-obzor-2026-a-7edd2f48.md`, `20-luchshikh-veb-skraperov-o-kotorykh-st-a0943e0b.md`, `data-acquisition-extraction-and-storage--91752930.md` | Follow the 3-tier ladder: **Tier 0** official APIs/feeds/sitemaps/OAI-PMH/Wikidata → **Tier 1** fast `httpx` + `rs-trafilatura`/`trafilatura` → **Tier 2** escalate to local **Playwright** (already installed in `.runtime/ms-playwright`!) or **Crawl4AI** (Apache-2.0, `github topics`) **only when Tier 1 returns `REJECTED_EMPTY_OR_STUB` ("may need JavaScript") or HTTP 403/WAF**—recovering OSF Preprints, modern React/SPA publisher sites, and JS book pages without slowing down static URLs. |
| **Scientific Repository Patterns & Defeating Pagination/Result Caps (HDRA)** | `scraping-scientific-web-repositories-cha-0f494257.md` (Meschenmoser et al.), `analyse-systematique-d-api-et-scraping-a-9d274b5c.md` (*HDRA*, Frihaoui et al., INFORSID 2026), `bhextract-extracao-de-dados-de-sites-de--804634f7.md` | Defeat per-query caps (`max_candidates_per_provider_language = 10`) by **querying across orthogonal dimensions** (e.g., by `type:book` vs `type:article`, `sort=cited_by_count:desc` vs `relevance`, author/co-author chaining from seed papers) and leveraging uniform OJS/SciELO journal structures (`bhextract`) rather than spamming 99 repetitive keyword queries. |
| **Concurrency, Backoff, Idempotent Hash Caching & Partial-Failure Isolation** | `web-scraping-e-llm-confronto-di-metodolo-e7ef2341.md`, `how-to-architect-a-document-extraction-p-fcb4673f.md` (*LandingAI*), `what-is-data-extraction-pipeline-archite-8d338d63.md` (*Openindex*), `web-scraping-extraction-of-deep-web-page-135560e0.md` | Use **per-provider bounded concurrency + per-host/IP throttling**, **exponential backoff (`1, 2, 4, 8, 16, 32s`) honoring `Retry-After`**, **idempotent MD5 caching of LLM responses** (never caching failures so resumes never re-pay for completed batches!), and **dead-letter / 3-way routing** (*Committed* vs *Missing/Canonical Reading List* vs *Needs Human Action*) instead of all-or-nothing batch aborts. |
| **Selector Monitoring & Hybrid Self-Healing** | `selectorwatch-sistema-de-deteccao-automa-17f5682a.md` (*SelectorWatch*, Zanco 2026), `scribes-web-scale-script-based-semi-stru-bbafed11.md` (*SCRIBES*, ICLR 2026), `complete-guide-to-web-scraping-2026-whit-21448758.md` | For `M12` extended-access selectors (`config/selectors.yaml`), distinguish transport errors from silent DOM/selector failures (`selector_empty`), log HTML parent fragments, and support attribute/similarity relocation (`Scrapling`) or LLM-assisted repair (91–100% auto-heal on tag/wrapper changes; note fallback to semantic extraction when CSS classes are webpack-hashed, where selector repair drops to 25%). |

---

## 5. Prioritized Improvement Roadmap

All recommendations are structured to respect `RAG_forge`'s strict `M01` module DAG (`M01` → `M18`), 300-line file / 40-line function ceilings, and `J3` staging-guard invariants.

### Priority P0 — Emergency Bug Fixes (Immediate Impact, Highest ROI)

These 7 surgical fixes immediately eliminate the worst failures observed in the Sociocracy build:

1. **Fix `M03` Rate-Limit Backoff & `M10` Partial LLM Verdict Retention**
   - **`M03/transport.py` & `openai_gateway.py`:** Parse HTTP `Retry-After` headers; raise `MAX_TRANSIENT_RETRIES` from `2` to `5` with true exponential backoff + jitter (`2s, 4s, 8s, 16s, 32s`, capped at `60s`) instead of `0.1s + 0.2s`. Add an optional per-minute pacing floor (or configurable `llm_min_interval_seconds`) so `ScoreBatch` doesn't trip Gemini's free-tier RPM limit.
   - **`M10/scoring.py` & `contracts.py`:** Stop throwing away completed batches when batch $k$ fails! Cache each completed batch in-memory/on-disk (idempotent MD5 cache per SWEET) and allow **partial LLM scoring** (`ranking_mode: "hybrid_partial"` or fallback per-batch) rather than discarding 170 valid scores. Increase default `llm_batch_size` from `10` to `20–25` (halving API call count for the same shortlist).
   - **`M10/planner.py`:** **Swap the order of enrichment and LLM ranking!** Run fast cosine pre-shortlist → **LLM relevance scoring & cut to `source_budget + reserve_budget`** → *then* run Unpaywall/OpenAlex DOI enrichment ONLY on the kept winners. This alone would have cut the ranking stage from **17.5 minutes to ~2 minutes**!

2. **Fix `M10/selection.py` Asymmetric Lexical Anchor Bug**
   - Keep **single-word high-specificity domain terms** (e.g., `"sociocracy"`) as valid anchors—do NOT discard 1-token `core_themes` via `MIN_MULTI_TOKEN_MATCH = 2`!
   - Separate **mandatory core anchors** (must match at least one localized variant of `"sociocracy"` / `"sociocracia"` / `"sociocratie"` / `"soziokratie"` / `"ソシオクラシー"` / `"социократ"`) from secondary facet themes (`"public sector"`, `"implementation"`).
   - Apply lexical anchor checking **symmetrically per language** using each language's verified native anchor term—never apply English phrases to Portuguese/Dutch/German/French/Spanish candidates, and never grant non-Latin scripts a free pass (`return True`)!

3. **Fix `M08` Book & Archive Harvesters**
   - **`M08/providers_open_library.py`:**
     - Add `ia` to `OPEN_LIBRARY_FIELDS` (`"key,title,subtitle,author_name,first_publish_year,isbn,language,ebook_access,first_sentence,ia,edition_count,ratings_average"`) so Archive.org open links are actually populated!
     - Stop sending 8-word AND queries to Open Library! Query Open Library with (a) short core-concept / subject queries (`subject:sociocracy`, `title:sociocracy`), AND (b) exact canonical book title/author queries (`title:"Many Voices One Song"`).
     - Sort/boost by `edition_count` / `readinglog_count` (Open Library's built-in canonical-book popularity signal!) and remove mandatory `language:eng` filter when searching exact canonical titles (many Open Library records omit the MARC language tag!).
   - **`M08/providers_internet_archive.py`:**
     - Switch from unranked `/services/search/v1/scrape` to **`https://archive.org/advancedsearch.php`** with `sort[]=downloads+desc` or relevance ranking (`output=json`), using concise topic/title queries instead of 8-word AND strings.

4. **Fix Per-Language / Per-Query Error Isolation Across All Harvesters (`M07`, `M08`, `M09`)**
   - Wrap each `(language, term)` request inside `WikipediaProvider`, `OpenAlexProvider`, `CrossrefProvider`, `DoajProvider`, `OpenLibraryProvider`, and `InternetArchiveProvider` in targeted error handling (`ProviderHttpError`, `ProviderResponseInvalid`, `ProviderTimeout`) that logs a warning and continues—so a single bad response on `th.wikipedia.org` **never** destroys results from the other 32 languages!
   - Fix `WikipediaProvider._wikipedia_terms()` to search concise **concept/entity queries** (e.g., `canonical_entities` + short topic anchor) rather than 8-word academic sentences.
   - Fix `ArxivProvider` query syntax (`all:"sociocracy"` or proper `AND` grouping instead of `all:word1 word2 ...`).

5. **Fix `M12` Telegram FloodWait Bug**
   - In `modules/M12_extended_access_adapter/src/m12_extended_access/telegram/polling.py`: wrap `client.get_messages()` and `client.get_message_by_id()` inside `call_with_flood_retry()`, allow up to 2 flood retries per call, and increase `poll_interval_seconds` from `0.5s` to `1.5–2.0s` (with exponential backoff `1s → 2s → 3s`) so polling a bot doesn't trigger Telegram's `7–9s` flood guard 27 times in a row.

6. **Fix `M17` Web UI Default Languages & Degraded-Run Diagnostics**
   - Do **not** pre-tick all 33 languages by default! Default to **Auto / Core (`en` + detected prompt language + top 3–5 relevant languages selected by the planner)**, with quick preset chips (`Core 5`, `Western/Academic`, `Global 12`, `All 33`) and a clear warning when selecting >10 languages.
   - Surface a **Build Health Banner** in the UI showing: `ranking_mode` (warning prominently if `embedding_only`!), per-provider candidate counts & failures (`wikipedia: error`, `semantic_scholar: 429`, `open_library: 3`), and rejection reasons/scores per source.

---

### Priority P1 — Canonical Source, Book & Entity Discovery (Directly Solving *Many Voices One Song*)

This phase transforms `RAG_forge` from a naive keyword scraper into an **entity-aware research discovery engine**:

1. **Upgrade `M05` `SemanticResearchBrief` to Entity- & Canonical-Work-Aware Planning**
   - Extend `BriefDraft` / `SemanticResearchBrief` with:
     - `mandatory_anchors: tuple[str, ...]` — 1–2 concise core concepts that **must** stay anchored (e.g., `"sociocracy"`).
     - `canonical_works: tuple[CanonicalWorkHint, ...]` — LLM-nominated foundational books, landmark papers, and standards (title, author(s), expected kind, why seminal) — e.g., *Many Voices One Song* (Ted J. Rau & Jerry Koch-Gonzalez), *We the People* (John Buck & Sharon Villines), *Sociocracy: The Organization of Decision-Making* (Gerard Endenburg), *Who Decides Who Decides* (Ted Rau), *The Sociocracy 3.0 Practical Guide* (James Priest & Bernhard Bockelbrink).
     - `key_entities_and_hubs: tuple[str, ...]` — foundational authors, organizations, and official domains (`Sociocracy For All`, `The Sociocracy Group`, `Sociocracy 3.0`).
     - `disambiguation_exclusions: tuple[str, ...]` — explicit false-friend exclusions (e.g., `"histology"`, `"biological tissue"`, `"Neo & Chen Singapore Dynamic Governance"`, `"COBIT IT governance"`).
     - `domain_profile: Literal["stem_biomed", "stem_cs_physics", "social_governance_business", "humanities", "general"]` — **routes providers intelligently** (skip PubMed & arXiv for governance unless explicitly relevant; swap Stack Exchange sites or skip tech-only sites!).
   - **Query Granularity Spectrum (3 Tiers instead of 3 long keyword salads):**
     - Query 1: **Short Core Anchor** (`"sociocracy"`, `"sociocracy governance"`) — guarantees high recall of foundational works.
     - Query 2: **Facet-Specific** (`"sociocracy" public administration OR municipality OR government`) — captures user's specific implementation angle.
     - Query 3: **Canonical Work / Author Direct Lookup** — searches each nominated canonical title+author directly in Open Library, Google Books, Crossref, OpenAlex, and Web Search!
   - **Wikidata / Wikipedia Interlanguage Anchor Verification:** Before querying non-English languages, resolve the core concept's Wikipedia/Wikidata Q-ID (e.g., `Q672276` = *Sociocracy*) via the free Wikimedia API (`action=wbgetentities` / `langlinks`) to obtain **verified native labels** (`pt: Sociocracia`, `nl: Sociocratie`, `de: Soziokratie`, `fr: Sociocratie`, `es: Sociocracia`, `ja: ソシオクラシー`, `ru: Социократия`) and automatically **skip languages that have no verified native term or literature**! This completely eliminates `"社会okratia"`, `"Xã hội học"`, and `"الحوكمة الاجتماعية"` hallucinations.

2. **Add High-Signal Book & Bibliographic Discovery Providers (`M08` & `M07`)**
   - **Google Books API** (free public volumes endpoint, `https://www.googleapis.com/books/v1/volumes?q=...`): returns authoritative book metadata, ISBN-13, descriptions, publisher info, preview links, and `infoLink` (*Many Voices One Song* is immediately returned in top results!).
   - **DOAB (Directory of Open Access Books)** & **OAPEN API**: free, legal, full-text open-access academic books (PDF/EPUB).
   - **OpenAlex Books & Most-Cited Works (`M07`):** Add a dedicated `type:book|monograph|review` + `sort=cited_by_count:desc` pass on the short core anchor (`"sociocracy"`) so the most-cited foundational papers and books in a field are **always** discovered alongside niche queries.
   - **Source-Kind Slot Quotas (`M10/selection.py`):** Reserve dedicated slots in `choose_slots()` for `canonical_works` / `book` / `overview` sources (e.g., at least 15–20% books/canonical works when available) so high-volume journal databases (Crossref) cannot crowd out books.

3. **Implement the GASEO Dual-Channel "Canonical Bibliography / Reading List" + Manual Local Import (`M14`, `M15`, `M17`)**
   - **Never discard undownloaded canonical sources!** Following GASEO's *Non-Substitution Principle*, persist a structured `reading_list.md` + `canonical_bibliography` table inside every Knowledge Pack listing all high-authority / canonical books and papers that could not be auto-extracted, with:
     - **Title, Authors, Year, ISBN/DOI, Citation Count / Authority Reason**
     - **Why it matters** (1-line rationale)
     - **Where to find / borrow / buy it** (direct clickable links to Open Library borrow page, WorldCat library finder `worldcat.org/isbn/{isbn}`, Google Books preview, publisher page, DOI landing page)
     - **Status badge** (`Full-text indexed` vs. `Cataloged — Full-text needed`).
   - **Add "Import Local File (PDF / EPUB / MD)" in `M17` & `M15`:** Next to any `Cataloged — Full-text needed` book in the UI (such as *Many Voices One Song*), provide an **"Attach Local PDF/EPUB"** button that feeds your local file through `M13` (extraction/OCR/chunking) and commits it into `M14` (`index.sqlite` + `corpus/`) under that exact `canonical_id`!

---

### Priority P2 — Citation Snowballing, Tiered Extraction & Concurrent Scraping

1. **1-Hop Citation & Reference Snowballing (`M06` / `M07` / `M09` / `M15`)**
   - Grounded in Hagen et al. (2016) & Tsafnat et al. (2014) from your KB:
     - Parse **Wikipedia's "References" and "Further reading" sections** (and Wikidata claims) from the main topic article (`en.wikipedia.org/wiki/Sociocracy`, `nl.wikipedia.org/wiki/Sociocratie`, `pt.wikipedia.org/wiki/Sociocracia`) to extract cited ISBNs, DOIs, and canonical book titles! (Wikipedia's English *Sociocracy* article directly cites *Many Voices One Song*, *We the People*, and Gerard Endenburg!)
     - Aggregate **`referenced_works`** from the top-ranked OpenAlex papers: any book/paper cited by $\ge 2$ seed papers is automatically promoted as a **high-priority canonical candidate** (even if it never matched a keyword query!).

2. **Tiered Fetching with Headless Browser Escalation (`M11` & `M13`)**
   - Add a **Tier-2 Playwright / Crawl4AI HTML fetch fallback** triggered *only* when Tier-1 `httpx` returns `REJECTED_EMPTY_OR_STUB` ("may need JavaScript") or soft HTTP 403/JS-challenge on high-priority HTML pages (e.g., OSF Preprints, university repositories, `sociocracyforall.org`). Reuse the already-provisioned Playwright browser in `.runtime/ms-playwright/`.
   - **Upgrade HTML Extraction (`M13/html_extract.py`):**
     - Evaluate **`rs-trafilatura`** (WCXB #1: **0.903 Test F1**, 44ms/page, huge gains on forums +0.22 F1 and collections/catalogs +0.20 F1) or add a **page-type-aware fallback** (`trafilatura` → `dom-distillation-markdown` preserving `<title>` / Open Graph / `JSON-LD` `Book`/`ScholarlyArticle` schema metadata, per SWEET Benchmark).
     - Extract and store structured **`JSON-LD` / `citation_*` meta tags** (`citation_title`, `citation_author`, `citation_isbn`, `citation_pdf_url`) to enrich bibliographic records and discover hidden PDF links.

3. **Concurrent Provider Harvesting (`M06`)**
   - Execute independent providers concurrently (`ThreadPoolExecutor(max_workers=6)`) while keeping the per-host politeness lock inside `PoliteClient` (and IP-grouped throttling as in Santosh & Lokesh, 2015). This cuts a 25-minute harvest down to **~3–5 minutes** without increasing load on any individual host!

4. **Expose API Keys for High-Quality Search Backends in the Web UI (`M17` Sources Tab)**
   - `M07` and `M09` *already implement* **Semantic Scholar**, **CORE**, **Tavily**, **Exa**, and **SearXNG**—yet `M17`'s **Sources** tab only exposes Telegram! Adding simple configuration fields in **Sources** for free/low-cost keys (Semantic Scholar free key, CORE free key, Tavily/Exa free tiers, or local Docker `SearXNG`) immediately replaces fragile `ddgs` (56 errors) and unlocks 2+ missing providers.

---

### Priority P3 — Precision Ranking, Topic Gating & Retrieval Quality

1. **Replace the Crude 5-Chunk E5 Topic Gate (`M15/topic_check.py`)**
   - Score **all chunks** (or sliding passage windows, computing `top-3` passage MaxSim + BM25 lexical anchor check on the full extracted text) instead of sampling only 5 arbitrary chunks.
   - Add a **lightweight local cross-encoder reranker** (e.g., `BAAI/bge-reranker-v2-m3` via ONNX/FastEmbed—multilingual, runs offline, zero LLM rate limits!) for both `M10` candidate ranking (making `embedding_only` fallback vastly more accurate!) and `M15` post-extraction topic verification.
   - Optionally support **Setwise / calibrated Pointwise LLM reranking** (Zhuang et al., 2024b; Sun et al., 2025 from your KB) when an LLM is configured, using the prompt's `inclusion_criteria` and `exclusion_criteria` (which `M05` ALREADY generates—and `M10/prompts.py` **never even passes to the LLM ranker!!**).
     > **Hidden Quick Win:** Look at `M10/prompts.py` lines 40–47: `M05` generates `inclusion_criteria`, `exclusion_criteria`, and `sub_questions`, yet `M10` discards them and only passes `canonical_title` and `core_themes` to the LLM scorer! Passing `inclusion_criteria` and `exclusion_criteria` into `build_score_request()` costs ~40 tokens and dramatically sharpens relevance judgment.

2. **Add an Automated Benchmark & Regression Harness (`M01` / Evaluation)**
   - Create a 5-topic canonical-recall benchmark suite (including **Sociocracy** with expected canonical hits: *Many Voices One Song*, *We the People*, *Sociocracy* Wikipedia, *Sociocracy For All*, Endenburg) measuring:
     - **Canonical Source Recall@K** (did the top foundational books/hubs appear in either the Corpus or the Canonical Reading List?)
     - **Topical Precision** (% of committed sources genuinely on-topic)
     - **Zero-Book Rate** & **Provider Survival Rate**.

---

## 6. Summary Implementation Matrix

| Priority | Module(s) | Change | Solves |
|---|---|---|---|
| **P0.1** | `M03`, `M10` | `Retry-After` + exponential backoff (`2–32s`), batch size `20`, partial LLM verdict retention, **LLM rank BEFORE OA enrichment** | Eliminates `429` collapse to `embedding_only`; saves ~15 min/build |
| **P0.2** | `M10` | Fix `_passes_lexical_anchor` (keep 1-word core anchors; symmetric multilingual check; remove non-Latin exemption) | Stops massacring `en`/`pt`/`nl`/`de`/`fr`/`es` & flooding `zh`/`ar` junk |
| **P0.3** | `M08` | Add `ia` to `OPEN_LIBRARY_FIELDS`; concise/subject/canonical-title queries; switch IA to `/advancedsearch.php` ranked | Restores Open Library & Internet Archive book discovery + open PDF links |
| **P0.4** | `M07`–`M09` | Per-language/per-query `try/except` isolation; concise Wikipedia entity queries; fix arXiv query syntax | Prevents single-language errors (`th.wikipedia.org`) from wiping 22+ languages |
| **P0.5** | `M12` | Wrap `poll_reply` `get_messages` in `call_with_flood_retry`; raise `poll_interval_seconds` to `1.5–2s` | Fixes 27/28 Telegram FloodWait failovers |
| **P0.6** | `M17` | Default to smart 5–6 languages (not all 33); show Build Health / Degraded-Mode banner & rejection reasons | Eliminates silent failures and 33-language quota burn |
| **P1.1** | `M05`, `M10` | Add `canonical_works`, `mandatory_anchors`, `domain_profile`, `disambiguation_exclusions`; pass `inclusion/exclusion_criteria` to `M10` scorer; verify translations via Wikidata `langlinks` | Directly searches for *Many Voices One Song*, stops mistranslations (`社会okratia`), skips irrelevant providers (`PubMed`) |
| **P1.2** | `M07`, `M08`, `M10` | Add **Google Books API**, **DOAB/OAPEN**, **OpenAlex `type:book` + `cited_by_count:desc`**, and book/canonical slot quotas | Solves the 0-book problem across ALL packs |
| **P1.3** | `M14`, `M15`, `M17` | Add **Canonical Bibliography / Reading List** (GASEO Resource Channel with ISBN/WorldCat/OpenLibrary/publisher links) + **Attach Local PDF/EPUB** UI | Guarantees seminal books are ALWAYS listed with where to find them, and lets you import your own copy |
| **P2.1** | `M06`–`M09`, `M15` | 1-hop **Citation & Wikipedia Reference Snowballing**; concurrent provider harvest; Tier-2 **Playwright/Crawl4AI** JS fallback; `rs-trafilatura` / `JSON-LD` preservation; **Sources** UI keys (Semantic Scholar, CORE, Tavily, Exa, SearXNG) | Discovers seminal works automatically by citation; recovers JS SPAs & non-article pages; 5× faster harvest |
| **P3.1** | `M04`, `M10`, `M15` | Offline multilingual cross-encoder (`bge-reranker-v2-m3`) + full-doc passage MaxSim + BM25 topic gate | Ends false `REJECTED_OFF_TOPIC` on genuine papers while blocking off-topic drift |

---

## 7. Immediate Practical Tips (Before Any Code Changes)

Until these fixes are implemented, you can get drastically better results on Sociocracy **today** by working around the current bugs:

1. **Untick almost all Search Languages:** Keep ONLY **`en`, `pt`, `nl`, `de`, `fr`, `es`** (6 languages instead of 33). This avoids Gemini 429 rate limits during LLM ranking, avoids the `th.wikipedia.org` crash, avoids `"社会okratia"` / Arabic / Indonesian / Amharic noise, and finishes in ~10 minutes instead of 1h 39m.
2. **Use `Standard` depth (40 sources) + tick `Review-Plan Mode`:** `Standard` keeps the LLM shortlist small (~120 items = 12 batches, staying under Gemini's RPM burst limit so LLM ranking succeeds!), and `Review-Plan Mode` lets you inspect and untick any off-topic items before downloading.
3. **Focus your prompt tightly:** e.g. `Sociocracy (dynamic governance, consent decision-making, Many Voices One Song, Gerard Endenburg): foundational theory, public administration and government case studies, adaptations`.
4. **Where to find *Many Voices One Song: Shared Power with Sociocracy* directly:**
   - **Authors & Edition:** Ted J. Rau & Jerry Koch-Gonzalez (Sociocracy For All / Institute for Peaceable Communities, Inc., June 2018, 294 pp.)
   - **Official Publisher (Sociocracy For All):** `https://www.sociocracyforall.org/many-voices-one-song/` (print, PDF/ebook, and free excerpt/guides, plus their extensive open library of Sociocracy articles & case studies)
   - **Verified ISBNs for library / catalog lookup:** **ISBN-13 `978-1-949183-00-9`** / **ISBN-10 `1949183009`** — searchable via Open Library (`openlibrary.org`), WorldCat (`search.worldcat.org`), and Hoopla Digital for local/digital library borrowing.
