# 09: M09 Content Extractor OCR and Chunker

**What to build:** A format extraction, integrity verification, portable OCR, and heading-aware chunking module that accepts a Staged Artifact Lease under a hard 15-minute extraction timeout, runs a deterministic Physical and Content Integrity Gate (magic bytes, corrupt stream detection, HTML error/stub rejection, minimum readable text density), extracts clean hierarchical Markdown from PDF, EPUB, HTML, Markdown, and plain-text documents, invokes zero-OS-install `rapidocr-onnxruntime` automatically on scanned image-only PDFs, and emits ordered chunks carrying page, section heading, and Canonical Source Identity metadata alongside an explicit Integrity Verdict.

**Blocked by:** 01: M01 Quality Gate and Workspace Guard, 02: M02 Runtime Config and Observability, 08: M08 Ephemeral Downloader and Staging Guard

**Status:** ready-for-agent

- [ ] Valid PDF, EPUB, HTML, and text fixtures produce clean hierarchical Markdown and overlapping heading-aware chunks with accurate page/section metadata and a passing Integrity Verdict.
- [ ] An image-only scanned PDF fixture automatically triggers portable `rapidocr-onnxruntime` OCR without requiring any system-installed Tesseract binary and extracts readable text.
- [ ] Corrupt PDFs, zero-byte files, and HTML error or login pages disguised with a `.pdf` URL are deterministically rejected with explicit failure verdicts and zero emitted chunks.
- [ ] Extraction exceeding the configured extraction timeout terminates cleanly with a timeout verdict rather than hanging.
- [ ] Module passes its offline fixture-driven CLI acceptance test and clears the M01 quality gate.
