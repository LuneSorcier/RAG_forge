import re
from dataclasses import dataclass

from m02_runtime.contracts import CanonicalSourceId
from m13_content_extractor.contracts import ExtractedChunk, TokenCounter
from m13_content_extractor.markdown_sections import DocumentSection, PageSpan

PARAGRAPH_BREAK: re.Pattern[str] = re.compile(r"\n{2,}")
SENTENCE_BOUNDARY: re.Pattern[str] = re.compile(
    "(?:[.!?][\"'\\)\\]]*(?=\\s+|$)|[\u3002\uff01\uff1f\u0964\u0965\u061f\u06d4\u1362])"
)
UNSPACED_END_MARKS: str = "\u3002\uff01\uff1f\u1362"


@dataclass(frozen=True)
class _SpanRange:
    start: int
    end: int
    page_number: int | None


@dataclass(frozen=True)
class _ChunkSlice:
    start: int
    end: int
    text: str
    join_before: str = "\n\n"


@dataclass(frozen=True)
class _ChunkingConfig:
    canonical_id: CanonicalSourceId
    token_counter: TokenCounter
    max_tokens: int
    overlap_tokens: int


def _join_spans(spans: tuple[PageSpan, ...]) -> tuple[str, tuple[_SpanRange, ...]]:
    parts: list[str] = []
    ranges: list[_SpanRange] = []
    cursor = 0
    for span in spans:
        cleaned = span.text.strip()
        if not cleaned:
            continue
        if parts:
            parts.append("\n\n")
            cursor += 2
        start = cursor
        parts.append(cleaned)
        cursor += len(cleaned)
        ranges.append(_SpanRange(start=start, end=cursor, page_number=span.page_number))
    return ("".join(parts), tuple(ranges))


def _page_bounds(
    ranges: tuple[_SpanRange, ...],
    start: int,
    end: int,
) -> tuple[int | None, int | None]:
    pages = [
        item.page_number
        for item in ranges
        if item.page_number is not None and item.end > start and item.start < end
    ]
    if not pages:
        return (None, None)
    return (min(pages), max(pages))


def _slice_from_window(raw: str, abs_start: int, join_before: str) -> _ChunkSlice | None:
    part = raw.strip()
    if not part:
        return None
    lead = len(raw) - len(raw.lstrip())
    start = abs_start + lead
    return _ChunkSlice(start=start, end=start + len(part), text=part, join_before=join_before)


def _split_paragraphs(text: str, base_offset: int) -> list[_ChunkSlice]:
    units: list[_ChunkSlice] = []
    cursor = 0
    for match in PARAGRAPH_BREAK.finditer(text):
        item = _slice_from_window(text[cursor : match.start()], base_offset + cursor, "\n\n")
        if item is not None:
            units.append(item)
        cursor = match.end()
    tail = _slice_from_window(text[cursor:], base_offset + cursor, "\n\n")
    if tail is not None:
        units.append(tail)
    return units


def _sentence_join_sep(prev_text: str) -> str:
    return "" if prev_text.endswith(tuple(UNSPACED_END_MARKS)) else " "


def _split_sentences(unit: _ChunkSlice) -> list[_ChunkSlice]:
    parts: list[_ChunkSlice] = []
    cursor = 0
    for match in SENTENCE_BOUNDARY.finditer(unit.text):
        pos = match.end()
        sep = unit.join_before if not parts else _sentence_join_sep(parts[-1].text)
        item = _slice_from_window(unit.text[cursor:pos], unit.start + cursor, sep)
        if item is not None:
            parts.append(item)
        cursor = pos
    sep = unit.join_before if not parts else _sentence_join_sep(parts[-1].text)
    tail = _slice_from_window(unit.text[cursor:], unit.start + cursor, sep)
    if tail is not None:
        parts.append(tail)
    return parts if parts else [unit]


def _max_prefix_end(text: str, start: int, token_counter: TokenCounter, max_tokens: int) -> int:
    low = start + 1
    high = len(text)
    best = low
    while low <= high:
        mid = (low + high) // 2
        if token_counter(text[start:mid]) <= max_tokens:
            best = mid
            low = mid + 1
        else:
            high = mid - 1
    return best


def _split_chars(
    unit: _ChunkSlice, token_counter: TokenCounter, max_tokens: int
) -> list[_ChunkSlice]:
    parts: list[_ChunkSlice] = []
    pos = 0
    length = len(unit.text)
    while pos < length:
        end = _max_prefix_end(unit.text, pos, token_counter, max_tokens)
        segment = unit.text[pos:end].strip()
        if segment:
            sep = unit.join_before if not parts else ""
            parts.append(
                _ChunkSlice(
                    start=unit.start + pos, end=unit.start + end, text=segment, join_before=sep
                )
            )
        pos = end
    return parts


def _expand_oversized_units(
    units: list[_ChunkSlice],
    token_counter: TokenCounter,
    max_tokens: int,
) -> list[_ChunkSlice]:
    expanded: list[_ChunkSlice] = []
    for unit in units:
        if token_counter(unit.text) <= max_tokens:
            expanded.append(unit)
            continue
        for sent in _split_sentences(unit):
            if token_counter(sent.text) <= max_tokens:
                expanded.append(sent)
            else:
                expanded.extend(_split_chars(sent, token_counter, max_tokens))
    return expanded


def _join_unit_texts(units: list[_ChunkSlice]) -> str:
    return (
        units[0].text + "".join(item.join_before + item.text for item in units[1:]) if units else ""
    )


def _tail_char_overlap(
    unit: _ChunkSlice,
    token_counter: TokenCounter,
    overlap_tokens: int,
) -> list[_ChunkSlice]:
    text = unit.text
    if len(text) <= 1:
        return []
    low = 1
    high = len(text) - 1
    best = 0
    while low <= high:
        mid = (low + high) // 2
        if token_counter(text[-mid:]) <= overlap_tokens:
            best = mid
            low = mid + 1
        else:
            high = mid - 1
    if best <= 0:
        return []
    return [_ChunkSlice(start=unit.end - best, end=unit.end, text=text[-best:], join_before="")]


def _collect_trailing(
    items: list[_ChunkSlice],
    token_counter: TokenCounter,
    overlap_tokens: int,
) -> list[_ChunkSlice]:
    kept: list[_ChunkSlice] = []
    for item in reversed(items):
        trial = [item, *kept]
        if token_counter(_join_unit_texts(trial)) <= overlap_tokens:
            kept = trial
        else:
            break
    return kept


def _compute_overlap_units(
    current: list[_ChunkSlice],
    token_counter: TokenCounter,
    overlap_tokens: int,
) -> list[_ChunkSlice]:
    if overlap_tokens <= 0 or not current:
        return []
    kept = _collect_trailing(current[1:], token_counter, overlap_tokens)
    if kept:
        return kept
    sentences = _split_sentences(current[-1])
    candidates = sentences if len(current) > 1 else sentences[1:]
    return _collect_trailing(candidates, token_counter, overlap_tokens) or _tail_char_overlap(
        current[-1], token_counter, overlap_tokens
    )


def _slice_to_chunk(slices: list[_ChunkSlice]) -> _ChunkSlice:
    return _ChunkSlice(start=slices[0].start, end=slices[-1].end, text=_join_unit_texts(slices))


def _pack_units(
    units: list[_ChunkSlice],
    token_counter: TokenCounter,
    max_tokens: int,
    overlap_tokens: int,
) -> list[_ChunkSlice]:
    packed: list[_ChunkSlice] = []
    current: list[_ChunkSlice] = []
    for unit in units:
        candidate = [*current, unit]
        if not current or token_counter(_join_unit_texts(candidate)) <= max_tokens:
            current = candidate
            continue
        packed.append(_slice_to_chunk(current))
        overlap = _compute_overlap_units(current, token_counter, overlap_tokens)
        while overlap and token_counter(_join_unit_texts([*overlap, unit])) > max_tokens:
            overlap = overlap[1:]
        current = [*overlap, unit]
    if current:
        packed.append(_slice_to_chunk(current))
    return packed


def _chunk_single_section(
    section: DocumentSection,
    cfg: _ChunkingConfig,
    start_index: int,
) -> list[ExtractedChunk]:
    full_text, ranges = _join_spans(section.spans)
    if not full_text:
        return []
    raw_units = _split_paragraphs(full_text, 0)
    units = _expand_oversized_units(raw_units, cfg.token_counter, cfg.max_tokens)
    slices = _pack_units(units, cfg.token_counter, cfg.max_tokens, cfg.overlap_tokens)
    chunks: list[ExtractedChunk] = []
    for offset, item in enumerate(slices):
        idx = start_index + offset
        page_start, page_end = _page_bounds(ranges, item.start, item.end)
        chunks.append(
            ExtractedChunk(
                chunk_id=f"{cfg.canonical_id}#chunk-{idx:04d}",
                canonical_id=cfg.canonical_id,
                chunk_index=idx,
                heading_path=section.heading_path,
                page_start=page_start,
                page_end=page_end,
                token_count=max(1, cfg.token_counter(item.text)),
                markdown_text=item.text,
            )
        )
    return chunks


def chunk_sections(
    canonical_id: CanonicalSourceId,
    sections: tuple[DocumentSection, ...],
    token_counter: TokenCounter,
    max_chunk_tokens: int,
    chunk_overlap_tokens: int,
) -> tuple[ExtractedChunk, ...]:
    cfg = _ChunkingConfig(canonical_id, token_counter, max_chunk_tokens, chunk_overlap_tokens)
    all_chunks: list[ExtractedChunk] = []
    for section in sections:
        all_chunks.extend(_chunk_single_section(section, cfg, len(all_chunks)))
    return tuple(all_chunks)
