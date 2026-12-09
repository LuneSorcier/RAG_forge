# 13: M13 Content Extractor, OCR and Chunker

Status: ready-for-agent
Blocked by: 01, 02
Golden SHA-256: 1c4024b80ee8ef9d6bb7e771909f039c711ee0113e7690a14f68cdca1e1a9c1a

**Source of truth:** `.scratch/rag-forge/spec.md`, section "M13 — Content Extractor, OCR and Chunker". Read its Cross-Module Rules, Shared Definitions, Names and Settings first. Where this ticket and the spec differ, the spec wins.

## What to build

Issues the deterministic Integrity Verdict and extracts PDF, EPUB, web HTML, Markdown and text into heading-aware chunks with per-script RapidOCR inside a killable child process.

- **Rules:** - **Child process.** It is started with `multiprocessing.get_context("spawn")` on every OS. It returns only plain data (Markdown, page spans, counts). Only the parent logs and chunks.
  - **Verdict, in this order:**
    1. `REJECTED_TOO_LARGE`: more than `max_pages` pages, or an EPUB whose unpacked size exceeds `max_unpacked_bytes`.
    2. `REJECTED_HTML_ERROR_PAGE`: a file declared or named as PDF or EPUB whose first bytes are HTML.
    3. `REJECTED_CORRUPT_FILE`, any of:
       - the format is unknown (the magic bytes are not PDF, EPUB/zip or HTML, and the bytes are not strict UTF-8 without NUL bytes);
       - a PDF lacks `startxref`, or lacks `%%EOF` within its last 1,024 bytes;
       - the parser fails.
    4. `REJECTED_EXTRACTION_TIMEOUT`: the child passes `timeout_seconds`.
    5. `REJECTED_EMPTY_OR_STUB`: fewer than `min_chars_per_page` characters per page on average after OCR. For HTML, Markdown and text, one page is 3,000 characters. `detail` names the cause when one is known: "no text recognition model for the <script> writing system", or "no readable text (the page may need JavaScript)".
    6. `VALID_OCR_TEXT` when at least one page needed OCR; otherwise `VALID_EMBEDDED_TEXT`.
  - **Formats:**
    - **PDF:** text through pypdfium2. Headings come from the document outline (`get_toc()`), and pages without an outline entry stay under the last heading.
    - **OCR:** a page with fewer than `ocr_min_page_chars` characters is rendered and read by RapidOCR with the shared PP-OCR detection model and a recognition model chosen this way: with `hint_from_record`, the model for `LANGUAGE_SCRIPT[language_hint]`; with a hint from the query only, the first OCR page is read with that model and with the `ocr_default_script` model, and the one that reads more characters is used for the rest of the document; with no hint, the `ocr_default_script` model. Japanese (`kana`) uses the PP-OCRv5 Chinese and Japanese model.
      - Ticket 13's first task records, per writing system, the ONNX recognition model, its dictionary, URL and SHA-256 (PP-OCRv5 where one exists, else PP-OCRv3), and which systems have none (Bengali and Ethiopic may have none). It also checks each Latin-script language's letters (for example Vietnamese stacked marks, Yoruba ẹ ọ ṣ, Hausa ɓ ɗ ƙ) against the Latin dictionary, and a language whose letters are missing is treated as having no model.
      - A scanned page whose system has no installed model counts as empty, and `detail` names the system.
      - `fetch_ocr_models` downloads only the requested systems into `paths.models_dir/rapidocr/<script>/`.
    - **EPUB:** read with `zipfile`. selectolax parses `META-INF/container.xml` and the OPF, and the spine gives the reading order.
    - **HTML and XHTML (not inside an EPUB):**
      1. selectolax collects links whose path ends in `.pdf`, `.epub` or `.txt`, makes relative ones absolute against `source_url` (dropping them when there is none), removes duplicates, and keeps the first `max_linked_documents` in document order as `linked_documents`.
      2. trafilatura (`output_format="markdown"`, comments off, tables on) extracts the main content.
      3. When trafilatura returns nothing, selectolax removes `script`, `style`, `nav`, `header` and `footer` and keeps `main` or `article` when present, and markdownify, with `heading_style="ATX"`, turns the rest into Markdown. EPUB chapters always use this path.
  - **Chunking.** Chunks never cross a heading, are at most `max_chunk_tokens` long, and overlap by `chunk_overlap_tokens`. Split points are tried in this order: paragraph breaks, sentence ends (`.` `!` `?` `。` `！` `？` `।` `॥` `؟` `۔` `።`), then single characters, so text without spaces is cut correctly.

## Interface

- **Folder:** `modules/M13_content_extractor_ocr_and_chunker/`, package `m13_content_extractor`
- **Depends On:** M02 (runtime libraries: pypdfium2, selectolax, markdownify, trafilatura, rapidocr, onnxruntime, httpx).
- **Input Contract:** `ExtractionRequest(canonical_id: CanonicalSourceId, file_path: Path, declared_content_type: str | None = None, source_title: str, source_kind: SourceKind, source_url: str | None = None, language_hint: LanguageCode | None = None, hint_from_record: bool = False)`; an injected `token_counter: Callable[[str], int]`; settings section `extraction` (`ExtractionSettings`).
- **Output Contract:** - **Entry functions:**
    - `api.extract(context: RuntimeContext, request: ExtractionRequest, token_counter: Callable[[str], int]) -> ExtractionOutcome`
    - `api.fetch_ocr_models(context: RuntimeContext, scripts: frozenset[ScriptName]) -> OcrModelReport`
    - `api.ocr_model_status(context: RuntimeContext, scripts: frozenset[ScriptName]) -> OcrModelReport`: read-only, never downloads
    - `api.check_ocr_runtime() -> OcrRuntimeStatus`: read-only probe verifying the OCR engine and system libraries (such as `libGL` on Linux) can load
  - **OCR status models:**
    - `OcrModelReport(installed: tuple[ScriptName, ...], not_installed: tuple[ScriptName, ...], unavailable: tuple[ScriptName, ...])`, where `unavailable` means no model exists for that system
    - `OcrRuntimeStatus(ok: bool, detail: str | None = None)`
  - **Verdict:**
    - `type VerdictCode = Literal["VALID_EMBEDDED_TEXT", "VALID_OCR_TEXT", "REJECTED_CORRUPT_FILE", "REJECTED_HTML_ERROR_PAGE", "REJECTED_EMPTY_OR_STUB", "REJECTED_TOO_LARGE", "REJECTED_EXTRACTION_TIMEOUT"]`
    - `IntegrityVerdict(passed: bool, verdict_code: VerdictCode, detected_format: Literal["pdf", "epub", "html", "markdown", "text", "unknown"], page_count: int, ocr_page_count: int, extracted_char_count: int, detail: str | None = None)`
  - **Chunks:** `ExtractedChunk(chunk_id: str, canonical_id: CanonicalSourceId, chunk_index: int, heading_path: tuple[str, ...], page_start: int | None, page_end: int | None, token_count: int, markdown_text: str)`.
  - **Outcome:** `ExtractionOutcome(canonical_id: CanonicalSourceId, verdict: IntegrityVerdict, full_markdown: str | None = None, chunks: tuple[ExtractedChunk, ...] = (), linked_documents: tuple[str, ...] = ())`.
  - **Commands:** `rag-forge-m13 fetch-ocr-models [script ...]` (with no argument it fetches every writing system that has a model) and `self-test`.
  - **Settings model:** `ExtractionSettings`.

## Acceptance

The ticket passes only when every check below prints `[PASS]` in this order and the last line reads `M13 ACCEPTANCE: PASS (19/19 checks)`.

- **Command:** run `run.bat m13 fetch-ocr-models` once (it needs internet), then `run.bat verify M13`. It uses 16 bundled sample files: one check per file, plus one check covering all chunks.
- **Checks (19):**
  1. `[PASS] Clean PDF: accepted, text read directly, 3 pages, its 3 chapter headings kept`
  2. `[PASS] Scanned Portuguese page: accepted after text recognition (OCR); "ação" and "informação" read correctly`
  3. `[PASS] Scanned Russian page: accepted after text recognition with the Cyrillic model; "информация" read correctly`
  4. `[PASS] Scanned Chinese page: accepted after text recognition with the Chinese model; "信息检索" read correctly`
  5. `[PASS] Scanned page in a writing system with no installed recognition model (test setting): rejected as empty, with a reason naming the writing system`
  6. `[PASS] EPUB book: accepted, chapters in reading order, headings kept`
  7. `[PASS] Web page: accepted, main text kept, menus, cookie banner and scripts removed, its 2 linked PDF files listed`
  8. `[PASS] Japanese text without spaces: accepted and cut at sentence ends`
  9. `[PASS] Markdown file: accepted, headings kept`
  10. `[PASS] Plain text file: accepted`
  11. `[PASS] Login page saved as .pdf: rejected as a web error page, 0 text pieces`
  12. `[PASS] File of random bytes: rejected as corrupt`
  13. `[PASS] PDF cut off halfway: rejected as corrupt`
  14. `[PASS] Empty 2-page PDF: rejected as empty`
  15. `[PASS] Deliberately slow file: stopped after 2 seconds (test setting), rejected as too slow, and the file could be deleted at once`
  16. `[PASS] EPUB that unpacks to more than the size limit: rejected as too large`
  17. `[PASS] Every text piece is at most 480 tokens and records its page numbers and section headings`
  18. `[PASS] All automated tests of this module passed`
  19. `[PASS] The run log has entries from this module and does not contain the test key`
- **Final line:** `M13 ACCEPTANCE: PASS (19/19 checks)`, then `RUNTIME LOG: <path>`.

## Definition of done

- [ ] First step: run `run.bat gate new-module M13 content_extractor_ocr_and_chunker`.
- [ ] Before writing code, the exact `[PASS] <sentence>` lines above are committed, one per line in this order with LF line endings and a single trailing LF, as `modules/M13_content_extractor_ocr_and_chunker/tests/acceptance.golden.txt`. `run.bat verify M13` refuses to run if that file changes.
- [ ] `run.bat gate check M13` ends with `GATE: PASS`.
- [ ] `run.bat verify M13` ends with `M13 ACCEPTANCE: PASS (19/19 checks)`.
- [ ] `run.bat verify all` still passes for every earlier module.
- [ ] A new entry `modules/M13_content_extractor_ocr_and_chunker/agent-logs/13-<UTC yyyymmddThhmmssZ>.md` has the headings Ticket, Summary, Files Changed, Gate Result, Acceptance Result, Source Tree Hash and Open Issues; its Source Tree Hash equals the value printed by `run.bat gate tree-hash M13`.

## Comments
