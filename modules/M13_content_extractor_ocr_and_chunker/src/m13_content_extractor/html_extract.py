import re
from urllib.parse import urljoin, urlparse

import trafilatura
from markdownify import markdownify
from selectolax.lexbor import LexborHTMLParser as HTMLParser
from selectolax.lexbor import LexborNode

from m13_content_extractor.paywall import (
    PAYWALL_PHRASES,
    PAYWALL_STUB_MAX_WORDS,
    is_academic_paywall_stub,
)

__all__ = (
    "DOC_LINK_SUFFIXES",
    "PAYWALL_PHRASES",
    "PAYWALL_STUB_MAX_WORDS",
    "collect_linked_documents",
    "extract_web_html",
    "html_to_markdown_fallback",
    "is_academic_paywall_stub",
)

DOC_LINK_SUFFIXES: tuple[str, ...] = (".pdf", ".epub", ".txt")
HTML_PATH_SUFFIXES: tuple[str, ...] = (".html", ".htm")
HTTP_SCHEMES: frozenset[str] = frozenset({"http", "https"})
NOISE_SELECTORS: tuple[str, ...] = ("script", "style", "nav", "header", "footer")
BLANK_LINES_PATTERN: re.Pattern[str] = re.compile(r"\n{3,}")
PDF_MIME: str = "application/pdf"
CITATION_PDF_META_NAME: str = "citation_pdf_url"
ALTERNATE_REL_VALUE: str = "alternate"
PDF_PATH_MARKER: str = "/pdf/"
DOWNLOAD_PATH_MARKER: str = "/download/"
PDF_KEYWORD: str = "pdf"
TRAFILATURA_RECALL_MIN_WORDS: int = 80
ASCII_CONTROL_MIN: int = 32
ASCII_DEL: int = 127


def _has_control_chars(text: str) -> bool:
    return any(ord(char) < ASCII_CONTROL_MIN or ord(char) == ASCII_DEL for char in text)


def _mime_type(raw_type: str | None) -> str:
    if raw_type is None:
        return ""
    return raw_type.split(";", maxsplit=1)[0].strip().lower()


def _parse_http_url(cleaned: str, source_url: str | None) -> str | None:
    try:
        parsed = urlparse(cleaned)
        if parsed.scheme and parsed.scheme.lower() in HTTP_SCHEMES:
            resolved = cleaned
        elif not parsed.scheme and source_url is not None:
            resolved = urljoin(source_url, cleaned)
        else:
            return None
        resolved_parsed = urlparse(resolved)
    except ValueError:
        return None
    valid = resolved_parsed.scheme.lower() in HTTP_SCHEMES and bool(resolved_parsed.netloc)
    return resolved if valid and not _has_control_chars(resolved) else None


def _resolve_http_url(raw_url: str, source_url: str | None) -> str | None:
    cleaned = raw_url.strip()
    if not cleaned or _has_control_chars(cleaned):
        return None
    return _parse_http_url(cleaned, source_url)


def _meta_citation_pdf_urls(tree: HTMLParser, source_url: str | None) -> list[str]:
    urls: list[str] = []
    for node in tree.css("meta[content]"):
        name = (node.attributes.get("name") or "").strip().lower()
        content = node.attributes.get("content")
        if name != CITATION_PDF_META_NAME or content is None:
            continue
        resolved = _resolve_http_url(content, source_url)
        if resolved is not None:
            urls.append(resolved)
    return urls


def _alternate_pdf_link_urls(tree: HTMLParser, source_url: str | None) -> list[str]:
    urls: list[str] = []
    for node in tree.css("link[href]"):
        rel_tokens = (node.attributes.get("rel") or "").lower().split()
        mime = _mime_type(node.attributes.get("type"))
        href = node.attributes.get("href")
        if ALTERNATE_REL_VALUE not in rel_tokens or mime != PDF_MIME or href is None:
            continue
        resolved = _resolve_http_url(href, source_url)
        if resolved is not None:
            urls.append(resolved)
    return urls


def _is_anchor_doc(node: LexborNode, resolved_url: str) -> bool:
    if _mime_type(node.attributes.get("type")) == PDF_MIME:
        return True
    path_lower = urlparse(resolved_url).path.lower()
    if path_lower.endswith(DOC_LINK_SUFFIXES):
        return True
    if PDF_PATH_MARKER in path_lower and not path_lower.endswith(HTML_PATH_SUFFIXES):
        return True
    label = f"{node.text(separator=' ')} {node.attributes.get('title') or ''}".casefold()
    return DOWNLOAD_PATH_MARKER in path_lower and PDF_KEYWORD in label


def _anchor_doc_urls(tree: HTMLParser, source_url: str | None) -> list[str]:
    urls: list[str] = []
    for node in tree.css("a[href]"):
        href = node.attributes.get("href")
        if href is None:
            continue
        resolved = _resolve_http_url(href, source_url)
        if resolved is not None and _is_anchor_doc(node, resolved):
            urls.append(resolved)
    return urls


def collect_linked_documents(
    html_text: str,
    source_url: str | None,
    max_linked_documents: int,
) -> tuple[str, ...]:
    if max_linked_documents <= 0:
        return ()
    tree = HTMLParser(html_text)
    candidates = (
        _meta_citation_pdf_urls(tree, source_url)
        + _alternate_pdf_link_urls(tree, source_url)
        + _anchor_doc_urls(tree, source_url)
    )
    seen: set[str] = set()
    collected: list[str] = []
    for url in candidates:
        if url in seen:
            continue
        seen.add(url)
        collected.append(url)
        if len(collected) >= max_linked_documents:
            break
    return tuple(collected)


def html_to_markdown_fallback(html_text: str) -> str:
    tree = HTMLParser(html_text)
    for selector in NOISE_SELECTORS:
        for node in tree.css(selector):
            node.decompose()
    container = tree.css_first("main") or tree.css_first("article") or tree.body
    fragment = (
        container.html
        if container is not None and container.html is not None
        else (tree.html or "")
    )
    rendered = str(markdownify(fragment, heading_style="ATX"))
    lines = [line.rstrip() for line in rendered.splitlines()]
    collapsed = BLANK_LINES_PATTERN.sub("\n\n", "\n".join(lines))
    return collapsed.strip()


def _text_richness(text: str) -> tuple[int, int]:
    return (len(text.split()), len(text))


def extract_web_html(
    html_text: str,
    source_url: str | None,
    max_linked_documents: int,
) -> tuple[str, tuple[str, ...]]:
    linked = collect_linked_documents(html_text, source_url, max_linked_documents)
    primary = trafilatura.extract(
        html_text,
        output_format="markdown",
        include_comments=False,
        include_tables=True,
        url=source_url,
    )
    primary_clean = primary.strip() if primary is not None else ""
    if len(primary_clean.split()) >= TRAFILATURA_RECALL_MIN_WORDS:
        return (primary_clean, linked)
    recalled = trafilatura.extract(
        html_text,
        output_format="markdown",
        include_comments=False,
        include_tables=True,
        favor_recall=True,
        url=source_url,
    )
    recalled_clean = recalled.strip() if recalled is not None else ""
    chosen = (
        recalled_clean
        if _text_richness(recalled_clean) > _text_richness(primary_clean)
        else primary_clean
    )
    if chosen:
        return (chosen, linked)
    return (html_to_markdown_fallback(html_text), linked)
