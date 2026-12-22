import json
from collections.abc import Mapping
from pathlib import Path
from typing import override

from m02_runtime.api import open_runtime
from m02_runtime.contracts import JsonValue, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestProvider,
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
)
from m08_books_archives.api import book_archive_providers
from m08_books_archives.providers_internet_archive import (
    ARCHIVE_FIELDS,
    archive_download_links,
    archive_isbn,
    parse_archive_item,
)
from m08_books_archives.providers_open_library import (
    OPEN_LIBRARY_FIELDS,
    parse_open_library_document,
)

EXPECTED_ARCHIVE_FIELDS: str = "identifier,title,creator,date,language,licenseurl,description,isbn"
EXPECTED_OPEN_LIBRARY_FIELDS: str = (
    "key,title,subtitle,author_name,first_publish_year,isbn,language,"
    "ebook_access,first_sentence,ia,edition_count,ratings_average"
)


class StubHttpClient(PoliteHttpClient):
    def __init__(self, responses: Mapping[str, JsonValue]) -> None:
        self._responses = dict(responses)

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (params, headers, secret_params)
        return self._responses[url]

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        _ = (url, params, headers, secret_params)
        return ""

    @override
    def post_json(
        self,
        url: str,
        body: Mapping[str, JsonValue],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (url, body, headers)
        return {}

    @override
    def post_form(
        self,
        url: str,
        form: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (url, form, headers)
        return {}


def _provider(providers: tuple[HarvestProvider, ...], name: str) -> HarvestProvider:
    for item in providers:
        if item.name == name:
            return item
    message = f"Missing provider {name}"
    raise AssertionError(message)


def _book_query(limit: int = 10) -> HarvestQuery:
    return HarvestQuery(
        topic_slug="marine-biology",
        language_queries=(
            LanguageQueries(
                language="en",
                academic_queries=(),
                book_queries=("marine biology",),
                web_queries=(),
            ),
        ),
        max_candidates_per_provider_language=limit,
    )


def _completed_log_payload(log_file: Path) -> dict[str, JsonValue]:
    records = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    completed = [entry for entry in records if entry["event"] == "provider_search_completed"]
    payload = completed[-1]["payload"]
    assert isinstance(payload, dict)
    return {str(key): value for key, value in payload.items()}


def _archive_stub_responses() -> dict[str, JsonValue]:
    return {
        "https://archive.org/advancedsearch.php": {
            "response": {
                "docs": [
                    {"identifier": "book_one", "title": "Book One", "language": "eng"},
                    {
                        "identifier": "book_two",
                        "title": "Book Two",
                        "language": "eng",
                        "isbn": "978-0-13-463837-9",
                    },
                    {"identifier": "book_three", "title": "Book Three", "language": "eng"},
                ]
            }
        },
        "https://archive.org/metadata/book_one": {
            "metadata": {"isbn": ["0-13-463837-9", "978-3-030-81464-9"]},
            "files": [{"name": "one.pdf", "format": "Text PDF"}],
        },
        "https://archive.org/metadata/book_two": {
            "metadata": {"isbn": "0134638379"},
            "files": [],
        },
        "https://archive.org/metadata/book_three": {
            "metadata": {"isbn": "0-201-63361-2"},
            "files": [],
        },
    }


def test_internet_archive_extracts_preferred_isbn_from_metadata_and_item(
    tmp_path: Path,
) -> None:
    assert ARCHIVE_FIELDS == EXPECTED_ARCHIVE_FIELDS
    assert (
        archive_isbn({"isbn": "0134638379"}, {"metadata": {"isbn": ["978-0-13-463837-9"]}})
        == "9780134638379"
    )
    assert archive_isbn({"identifier": "no_isbn"}, {"metadata": {}}) is None
    parsed = parse_archive_item(
        {"identifier": "bk", "title": "Sample"},
        (),
        "en",
        metadata={"metadata": {"isbn": "978-3-030-81464-9"}},
    )
    assert parsed is not None
    assert parsed.isbn == "9783030814649"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        provider = _provider(book_archive_providers(context), "internet_archive")
        batch = run_harvest(
            context, _book_query(), (provider,), StubHttpClient(_archive_stub_responses())
        )
        payload = _completed_log_payload(context.logger.log_file)
    assert [item.isbn for item in batch.candidates] == [
        "9783030814649",
        "9780134638379",
        "0201633612",
    ]
    assert (payload["with_isbn_count"], payload["with_open_url_count"]) == (3, 1)


def test_archive_download_links_orders_pdf_epub_text_and_excludes_protected() -> None:
    metadata: dict[str, JsonValue] = {
        "files": [
            {"name": "book.djvu.txt", "format": "DjVuTXT"},
            {"name": "book.epub", "format": "EPUB"},
            {"name": "locked.pdf", "format": "LCP Encrypted PDF"},
            {"name": "text_layer.pdf", "format": "Text PDF"},
            {"name": "private.pdf", "format": "Text PDF", "private": True},
            {"name": "plain.txt", "format": "Plain Text"},
            {"name": "scan.pdf", "format": "Image Container PDF"},
            {"name": "text_layer.pdf", "format": "Text PDF"},
            {"name": "drm.epub", "format": "DRM EPUB"},
        ]
    }
    assert archive_download_links("bk", metadata) == (
        "https://archive.org/download/bk/text_layer.pdf",
        "https://archive.org/download/bk/scan.pdf",
        "https://archive.org/download/bk/book.epub",
        "https://archive.org/download/bk/book.djvu.txt",
        "https://archive.org/download/bk/plain.txt",
    )


def _open_library_public_doc() -> dict[str, JsonValue]:
    return {
        "key": "/works/OL100W",
        "title": "Public Archive Book",
        "isbn": ["9780134638379"],
        "language": ["eng"],
        "ebook_access": "public",
        "ia": [
            "../escape",
            "bad/slash",
            "has space",
            ".",
            "..",
            "valid_book_1",
            "valid_book_1",
            "valid-book.2",
            "valid_book_3",
            "valid_book_4",
        ],
    }


def test_open_library_public_ia_builds_safe_archive_links_with_expected_fields(
    tmp_path: Path,
) -> None:
    assert OPEN_LIBRARY_FIELDS == EXPECTED_OPEN_LIBRARY_FIELDS
    public_doc = _open_library_public_doc()
    candidate = parse_open_library_document(public_doc, "en")
    assert candidate is not None
    assert candidate.open_download_urls == (
        "https://archive.org/download/valid_book_1/valid_book_1.pdf",
        "https://archive.org/download/valid-book.2/valid-book.2.pdf",
        "https://archive.org/download/valid_book_3/valid_book_3.pdf",
        "https://archive.org/details/valid_book_1",
        "https://archive.org/details/valid-book.2",
        "https://archive.org/details/valid_book_3",
    )
    for access in ("borrowable", "no_ebook", None):
        non_public = dict(public_doc)
        non_public["ebook_access"] = access
        parsed = parse_open_library_document(non_public, "en")
        assert parsed is not None
        assert parsed.open_download_urls == ()
    responses: dict[str, JsonValue] = {
        "https://openlibrary.org/search.json": {"docs": [public_doc]}
    }
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        provider = _provider(book_archive_providers(context), "open_library")
        run_harvest(context, _book_query(), (provider,), StubHttpClient(responses))
        payload = _completed_log_payload(context.logger.log_file)
    assert (payload["with_isbn_count"], payload["with_open_url_count"]) == (1, 1)
