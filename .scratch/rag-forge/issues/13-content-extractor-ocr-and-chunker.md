# 13: M13 Content Extractor, OCR and Chunker

Status: ready-for-agent
Blocked by: 01, 02
Golden SHA-256: 2427b23367a39d311d46d617aaf50658a35ad2dddaf3c58c491e76876b726483

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M13 — Content Extractor, OCR and Chunker". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Issues the Integrity Verdict and turns PDF, EPUB, HTML, Markdown and text into heading-structured Markdown. Parsing and OCR run in a child process that is killed at the deadline. The parent then cuts heading-aware chunks with an injected token counter.

- **Rules:** 
  - **Child process.** It is started with `multiprocessing.get_context("spawn")` on every OS. It returns only plain data (Markdown, page spans, counts). Only the parent logs and chunks.
  - **Verdict, in this order:**
    1. `REJECTED_TOO_LARGE`: more than `max_pages` pages, or an EPUB whose unpacked size exceeds `max_unpacked_bytes`.
    2. `REJECTED_HTML_ERROR_PAGE`: a file declared or named as PDF or EPUB whose first bytes are HTML.
    3. `REJECTED_CORRUPT_FILE`, any of:
       - the format is unknown (the magic bytes are not PDF, EPUB/zip or HTML, and the bytes are not strict UTF-8 without NUL bytes);
       - a PDF lacks `startxref`, or lacks `%%EOF` within its last 1,024 bytes;
       - the parser fails.
    4. `REJECTED_EXTRACTION_TIMEOUT`: the child passes `timeout_seconds`.
    5. `REJECTED_EMPTY_OR_STUB`: fewer than `min_chars_per_page` characters per page on average after OCR. For HTML, Markdown and text, one page is 3,000 characters.
    6. `VALID_OCR_TEXT` when at least one page needed OCR; otherwise `VALID_EMBEDDED_TEXT`.
  - **Formats:**
    - **PDF:** text through pypdfium2. Headings come from the document outline (`get_toc()`), and pages without an outline entry stay under the last heading.
    - **OCR:** a page with fewer than `ocr_min_page_chars` characters is rendered and read by RapidOCR with the PP-OCR Latin recognition model and dictionary. `fetch_ocr_models` downloads these into `paths.models_dir/rapidocr`, using URLs and SHA-256 values that ticket 13's first task records.
    - **EPUB:** read with `zipfile`. selectolax parses `META-INF/container.xml` and the OPF, and the spine gives the reading order.
    - **HTML and XHTML:** selectolax removes `script`, `style`, `nav`, `header` and `footer` and keeps `main` or `article` when present. markdownify, with `heading_style="ATX"`, turns the rest into Markdown.
  - **Chunking.** Chunks never cross a heading, are at most `max_chunk_tokens` long, and overlap by `chunk_overlap_tokens`.

## Interface

- **Folder:** `modules/M13_content_extractor_ocr_and_chunker/`, package `m13_content_extractor`
- **Depends On:** M02 (runtime libraries: pypdfium2, selectolax, markdownify, rapidocr-onnxruntime).
- **Input Contract:** `ExtractionRequest(canonical_id, file_path: Path, declared_content_type?, source_title)`; an injected `token_counter: Callable[[str], int]`; settings section `extraction`.
- **Output Contract:** 
  - **Entry functions:**
    - `api.extract(context, request, token_counter) -> ExtractionOutcome`
    - `api.fetch_ocr_models(context) -> None`
  - **Verdict:** `IntegrityVerdict(passed: bool, verdict_code: Literal["VALID_EMBEDDED_TEXT", "VALID_OCR_TEXT", "REJECTED_CORRUPT_FILE", "REJECTED_HTML_ERROR_PAGE", "REJECTED_EMPTY_OR_STUB", "REJECTED_TOO_LARGE", "REJECTED_EXTRACTION_TIMEOUT"], detected_format: Literal["pdf", "epub", "html", "markdown", "text", "unknown"], page_count: int, ocr_page_count: int, extracted_char_count: int)`.
  - **Chunks:** `ExtractedChunk(chunk_id, canonical_id, chunk_index: int, heading_path, page_start: int?, page_end: int?, token_count: int, markdown_text)`.
  - **Outcome:** `ExtractionOutcome(canonical_id, verdict, full_markdown?, chunks: tuple[ExtractedChunk, ...])`.
  - **Commands:** `rag-forge-m13 fetch-ocr-models` and `self-test`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M13 ACCEPTANCE: PASS (15/15 checks)`.

- **Command:** run `run.bat m13 fetch-ocr-models` once (it needs internet), then `run.bat verify M13`. It uses 12 bundled sample files: one check per file, plus one check covering all chunks.
- **Checks (15):**
  1. `[PASS] Clean PDF: accepted, text read directly, 3 pages, its 3 chapter headings kept`
  2. `[PASS] Scanned Portuguese page: accepted after text recognition (OCR); "ação" and "informação" read correctly`
  3. `[PASS] EPUB book: accepted, chapters in reading order, headings kept`
  4. `[PASS] HTML article: accepted, menus and scripts removed, headings kept`
  5. `[PASS] Markdown file: accepted, headings kept`
  6. `[PASS] Plain text file: accepted`
  7. `[PASS] Login page saved as .pdf: rejected as a web error page, 0 text pieces`
  8. `[PASS] File of random bytes: rejected as corrupt`
  9. `[PASS] PDF cut off halfway: rejected as corrupt`
  10. `[PASS] Empty 2-page PDF: rejected as empty`
  11. `[PASS] Deliberately slow file: stopped after 2 seconds (test setting), rejected as too slow, and the file could be deleted at once`
  12. `[PASS] EPUB that unpacks to more than the size limit: rejected as too large`
  13. `[PASS] Every text piece is at most 480 tokens and records its page numbers and section headings`
  14. `[PASS] All automated tests of this module passed`
  15. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M13 ACCEPTANCE: PASS (15/15 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M13 content_extractor_ocr_and_chunker`.
- [ ] Before writing code, the check sentences above are committed, one per line in this order, as `modules/M13_content_extractor_ocr_and_chunker/tests/acceptance.golden.txt`. `run.bat verify M13` refuses to run if that file changes.
- [ ] `run.bat gate check M13` ends with `GATE: PASS`.
- [ ] `run.bat verify M13` ends with `M13 ACCEPTANCE: PASS (15/15 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M13_content_extractor_ocr_and_chunker/agent-logs/13-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M13`.

## Comments
