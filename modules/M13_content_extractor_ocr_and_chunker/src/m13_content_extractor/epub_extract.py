import posixpath
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from m13_content_extractor.contracts import VerdictCode
from m13_content_extractor.html_extract import html_to_markdown_fallback

ZIP_READ_CHUNK: int = 65536


@dataclass(frozen=True)
class EpubExtractResult:
    markdown_text: str
    rejection_code: VerdictCode | None = None
    detail: str | None = None


class _EpubSizeExceededError(ValueError):
    pass


def _read_zip_member_bounded(
    archive: zipfile.ZipFile,
    member_name: str,
    remaining_budget: int,
) -> tuple[bytes, int]:
    chunks: list[bytes] = []
    consumed = 0
    with archive.open(member_name, "r") as handle:
        while True:
            block = handle.read(ZIP_READ_CHUNK)
            if not block:
                break
            consumed += len(block)
            if consumed > remaining_budget:
                raise _EpubSizeExceededError
            chunks.append(block)
    return (b"".join(chunks), remaining_budget - consumed)


def _find_opf_path(container_xml: str) -> str | None:
    tree = HTMLParser(container_xml)
    node = tree.css_first("rootfile[full-path]")
    if node is None:
        return None
    return node.attributes.get("full-path")


def _parse_opf_spine(opf_xml: str, opf_dir: str) -> list[str]:
    tree = HTMLParser(opf_xml)
    manifest: dict[str, str] = {}
    for item in tree.css("manifest item"):
        item_id = item.attributes.get("id")
        href = item.attributes.get("href")
        if item_id and href:
            decoded = unquote(href)
            joined = posixpath.normpath(posixpath.join(opf_dir, decoded)) if opf_dir else decoded
            manifest[item_id] = joined
    spine_paths: list[str] = []
    for itemref in tree.css("spine itemref"):
        idref = itemref.attributes.get("idref")
        if idref and idref in manifest:
            spine_paths.append(manifest[idref])
    return spine_paths


def _extract_chapters(
    archive: zipfile.ZipFile,
    spine_paths: list[str],
    budget: int,
) -> str:
    chapters: list[str] = []
    remaining = budget
    for chapter_path in spine_paths:
        raw_html, remaining = _read_zip_member_bounded(archive, chapter_path, remaining)
        md = html_to_markdown_fallback(raw_html.decode("utf-8", errors="replace"))
        if md:
            chapters.append(md)
    return "\n\n".join(chapters).strip()


def _read_epub_archive(archive: zipfile.ZipFile, max_unpacked_bytes: int) -> EpubExtractResult:
    declared_total = sum(info.file_size for info in archive.infolist())
    if declared_total > max_unpacked_bytes:
        return EpubExtractResult(
            markdown_text="",
            rejection_code="REJECTED_TOO_LARGE",
            detail=f"EPUB unpacked size {declared_total} exceeds {max_unpacked_bytes}",
        )
    container_bytes, budget = _read_zip_member_bounded(
        archive, "META-INF/container.xml", max_unpacked_bytes
    )
    opf_path = _find_opf_path(container_bytes.decode("utf-8"))
    if opf_path is None:
        return EpubExtractResult(
            markdown_text="",
            rejection_code="REJECTED_CORRUPT_FILE",
            detail="EPUB container.xml has no rootfile",
        )
    opf_bytes, budget = _read_zip_member_bounded(archive, opf_path, budget)
    spine_paths = _parse_opf_spine(opf_bytes.decode("utf-8"), posixpath.dirname(opf_path))
    if not spine_paths:
        return EpubExtractResult(
            markdown_text="",
            rejection_code="REJECTED_CORRUPT_FILE",
            detail="EPUB spine has no readable chapters",
        )
    return EpubExtractResult(markdown_text=_extract_chapters(archive, spine_paths, budget))


def extract_epub(file_path: Path, max_unpacked_bytes: int) -> EpubExtractResult:
    try:
        with zipfile.ZipFile(file_path, "r") as archive:
            return _read_epub_archive(archive, max_unpacked_bytes)
    except _EpubSizeExceededError:
        return EpubExtractResult(
            markdown_text="",
            rejection_code="REJECTED_TOO_LARGE",
            detail=f"EPUB unpacked size exceeds {max_unpacked_bytes}",
        )
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError, OSError) as exc:
        return EpubExtractResult(
            markdown_text="",
            rejection_code="REJECTED_CORRUPT_FILE",
            detail=f"Corrupt EPUB archive: {exc}",
        )
