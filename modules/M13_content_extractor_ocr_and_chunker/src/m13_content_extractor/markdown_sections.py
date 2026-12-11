import math
import re
from dataclasses import dataclass

HEADING_PATTERN: re.Pattern[str] = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
FENCE_PATTERN: re.Pattern[str] = re.compile(r"^(`{3,}|~{3,})")
WHITESPACE_RUN: re.Pattern[str] = re.compile(r"\s+")
VIRTUAL_PAGE_CHARS: int = 3000


@dataclass(frozen=True)
class PageSpan:
    page_number: int | None
    text: str


@dataclass(frozen=True)
class DocumentSection:
    heading_path: tuple[str, ...]
    spans: tuple[PageSpan, ...]


def count_extracted_chars(text: str) -> int:
    normalized = WHITESPACE_RUN.sub(" ", text).strip()
    return len(normalized)


def virtual_page_count(char_count: int) -> int:
    if char_count <= 0:
        return 0
    return max(1, math.ceil(char_count / VIRTUAL_PAGE_CHARS))


def _update_heading_stack(
    stack: list[tuple[int, str]],
    level: int,
    title: str,
) -> tuple[str, ...]:
    while stack and stack[-1][0] >= level:
        stack.pop()
    stack.append((level, title))
    return tuple(item[1] for item in stack)


def _flush_section(
    sections: list[DocumentSection],
    heading_path: tuple[str, ...],
    lines: list[str],
    page_number: int | None,
) -> None:
    non_heading = [line for line in lines if line.strip() and HEADING_PATTERN.match(line) is None]
    if heading_path and not non_heading:
        return
    body = "\n".join(lines).strip()
    if not body:
        return
    sections.append(
        DocumentSection(
            heading_path=heading_path,
            spans=(PageSpan(page_number=page_number, text=body),),
        )
    )


def parse_markdown_sections(
    markdown_text: str,
    page_number: int | None = None,
) -> tuple[DocumentSection, ...]:
    sections: list[DocumentSection] = []
    stack: list[tuple[int, str]] = []
    current_path: tuple[str, ...] = ()
    buffer: list[str] = []
    in_fence = False
    for raw_line in markdown_text.splitlines():
        if FENCE_PATTERN.match(raw_line.lstrip()) is not None:
            in_fence = not in_fence
            buffer.append(raw_line)
            continue
        heading_match = None if in_fence else HEADING_PATTERN.match(raw_line)
        if heading_match is not None:
            _flush_section(sections, current_path, buffer, page_number)
            buffer = [raw_line]
            level = len(heading_match.group(1))
            title = heading_match.group(2).strip()
            current_path = _update_heading_stack(stack, level, title)
            continue
        buffer.append(raw_line)
    _flush_section(sections, current_path, buffer, page_number)
    return tuple(sections)
