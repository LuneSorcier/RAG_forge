import re
from urllib.parse import urljoin, urlparse

import trafilatura
from markdownify import markdownify
from selectolax.lexbor import LexborHTMLParser as HTMLParser

DOC_LINK_SUFFIXES: tuple[str, ...] = (".pdf", ".epub", ".txt")
HTTP_SCHEMES: frozenset[str] = frozenset({"http", "https"})
NOISE_SELECTORS: tuple[str, ...] = ("script", "style", "nav", "header", "footer")
BLANK_LINES_PATTERN: re.Pattern[str] = re.compile(r"\n{3,}")
PAYWALL_STRIP_SELECTORS: tuple[str, ...] = ("script", "style")
WHITESPACE_PATTERN: re.Pattern[str] = re.compile(r"\s+")
PAYWALL_STUB_MAX_WORDS: int = 1500
PAYWALL_PHRASES: tuple[str, ...] = (
    "buy this article",
    "access through your institution",
    "log in via an institution",
    "rent or buy",
    "purchase pdf",
    "buy article pdf",
    "purchase this article",
    "sign in via your institution",
)


def _resolve_doc_url(href: str, source_url: str | None) -> str | None:
    cleaned = href.strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    resolved: str | None = None
    if parsed.scheme and parsed.scheme.lower() in HTTP_SCHEMES:
        resolved = cleaned
    elif not parsed.scheme and source_url is not None:
        resolved = urljoin(source_url, cleaned)
    if resolved is None:
        return None
    resolved_parsed = urlparse(resolved)
    valid = (
        resolved_parsed.scheme.lower() in HTTP_SCHEMES
        and resolved_parsed.path.lower().endswith(DOC_LINK_SUFFIXES)
    )
    return resolved if valid else None


def collect_linked_documents(
    html_text: str,
    source_url: str | None,
    max_linked_documents: int,
) -> tuple[str, ...]:
    if max_linked_documents <= 0:
        return ()
    tree = HTMLParser(html_text)
    seen: set[str] = set()
    collected: list[str] = []
    for node in tree.css("a[href]"):
        href = node.attributes.get("href")
        if href is None:
            continue
        resolved = _resolve_doc_url(href, source_url)
        if resolved is None or resolved in seen:
            continue
        seen.add(resolved)
        collected.append(resolved)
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


def extract_web_html(
    html_text: str,
    source_url: str | None,
    max_linked_documents: int,
) -> tuple[str, tuple[str, ...]]:
    linked = collect_linked_documents(html_text, source_url, max_linked_documents)
    extracted = trafilatura.extract(
        html_text,
        output_format="markdown",
        include_comments=False,
        include_tables=True,
        url=source_url,
    )
    if extracted is not None and extracted.strip():
        return (extracted.strip(), linked)
    return (html_to_markdown_fallback(html_text), linked)


def _normalize_for_match(text: str) -> str:
    return WHITESPACE_PATTERN.sub(" ", text).strip().casefold()


def _visible_html_text(html_text: str) -> str:
    tree = HTMLParser(html_text)
    for selector in PAYWALL_STRIP_SELECTORS:
        for node in tree.css(selector):
            node.decompose()
    return tree.text(separator=" ")


def is_academic_paywall_stub(html_text: str, extracted_markdown: str) -> bool:
    if len(extracted_markdown.split()) >= PAYWALL_STUB_MAX_WORDS:
        return False
    combined = (
        f"{_normalize_for_match(extracted_markdown)} "
        f"{_normalize_for_match(_visible_html_text(html_text))}"
    )
    return any(phrase in combined for phrase in PAYWALL_PHRASES)
