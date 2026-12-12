import textwrap

LINE_WIDTH_CHARS: int = 86
LINES_PER_PAGE: int = 48
FONT_SIZE_POINTS: int = 11
LINE_LEADING_POINTS: int = 14
TEXT_LEFT_POINTS: int = 72
TEXT_TOP_POINTS: int = 740
FIRST_PAGE_OBJECT: int = 4


def _escape_pdf_text(line: str) -> str:
    return line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrapped_lines(page_text: str) -> tuple[str, ...]:
    lines: list[str] = []
    for paragraph in page_text.split("\n"):
        lines.extend(textwrap.wrap(paragraph, LINE_WIDTH_CHARS) or [""])
    return tuple(lines[:LINES_PER_PAGE])


def _content_stream(page_text: str) -> bytes:
    commands = [
        "BT",
        f"/F1 {FONT_SIZE_POINTS} Tf",
        f"{LINE_LEADING_POINTS} TL",
        f"{TEXT_LEFT_POINTS} {TEXT_TOP_POINTS} Td",
    ]
    commands.extend(f"({_escape_pdf_text(line)}) Tj T*" for line in _wrapped_lines(page_text))
    commands.append("ET")
    return "\n".join(commands).encode("latin-1", errors="replace")


def _page_objects(pages: tuple[str, ...]) -> list[bytes]:
    objects: list[bytes] = []
    for position, page_text in enumerate(pages):
        content_number = FIRST_PAGE_OBJECT + 2 * position + 1
        objects.append(
            (
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_number} 0 R >>"
            ).encode("ascii")
        )
        stream = _content_stream(page_text)
        header = f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
        objects.append(header + stream + b"\nendstream")
    return objects


def build_text_pdf(pages: tuple[str, ...]) -> bytes:
    page_refs = " ".join(f"{FIRST_PAGE_OBJECT + 2 * index} 0 R" for index in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{page_refs}] /Count {len(pages)} >>".encode("ascii"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        *_page_objects(pages),
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    output.extend("".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode("ascii"))
    trailer = f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n"
    output.extend(trailer.encode("ascii") + b"%%EOF\n")
    return bytes(output)
