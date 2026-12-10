import json
from collections.abc import Mapping
from typing import override

import pytest

from m02_runtime.contracts import JsonValue
from m06_harvest_core.contracts import PoliteHttpClient, ProviderResponseInvalid
from m08_books_archives.fixtures_spec import english_fixture_query, russian_fixture_query
from m08_books_archives.parsing import normalize_isbn, preferred_isbn
from m08_books_archives.providers_internet_archive import (
    archive_download_links,
    archive_search_request,
    is_allowed_download_format,
    parse_archive_item,
)
from m08_books_archives.providers_open_library import (
    open_library_request,
    parse_open_library_document,
)


class CannedHttpClient(PoliteHttpClient):
    def __init__(self, answers: Mapping[str, JsonValue]) -> None:
        self._answers = answers
        self.requested: list[tuple[str, dict[str, str]]] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        self.requested.append((url, dict(params)))
        return self._answers[url]

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        return json.dumps(self.get_json(url, params))

    @override
    def post_json(
        self, url: str, body: Mapping[str, JsonValue], headers: Mapping[str, str] | None = None
    ) -> JsonValue:
        raise ProviderResponseInvalid(url)

    @override
    def post_form(
        self, url: str, form: Mapping[str, str], headers: Mapping[str, str] | None = None
    ) -> JsonValue:
        raise ProviderResponseInvalid(url)


def test_open_library_request_puts_marc_language_in_q() -> None:
    url, params = open_library_request(" поиск ", "ru", 7)
    assert url == "https://openlibrary.org/search.json"
    assert params["q"] == "поиск language:rus"
    assert params["limit"] == "7"
    assert "language" not in params


def test_open_library_document_parsing() -> None:
    document: JsonValue = {
        "key": "/works/OL1W",
        "title": "Title",
        "subtitle": "Sub",
        "author_name": ["Ann"],
        "first_publish_year": 1999,
        "isbn": ["0-13-463837-9", "9780134638379"],
        "language": ["eng"],
        "ebook_access": "public",
    }
    candidate = parse_open_library_document(document, "en")
    assert candidate is not None
    assert candidate.title == "Title: Sub"
    assert candidate.isbn == "9780134638379"
    assert candidate.landing_url == "https://openlibrary.org/works/OL1W"
    assert candidate.license_label == "public domain"
    assert (candidate.language, candidate.language_from_record) == ("en", True)
    assert parse_open_library_document({"title": "No key"}, "en") is None
    assert parse_open_library_document("junk", "en") is None


def test_isbn_normalisation() -> None:
    assert normalize_isbn("0-13-463837-9") == "0134638379"
    assert normalize_isbn("12345") is None
    assert preferred_isbn(("0134638379", "9780134638379")) == "9780134638379"
    assert preferred_isbn(("bad",)) is None


def test_archive_formats_and_links() -> None:
    assert is_allowed_download_format("Text PDF")
    assert is_allowed_download_format("EPUB")
    assert is_allowed_download_format("DjVuTXT")
    assert not is_allowed_download_format("VBR MP3")
    assert not is_allowed_download_format("Single Page Processed JP2 ZIP")
    metadata: dict[str, JsonValue] = {
        "files": [
            {"name": "book.pdf", "format": "Text PDF"},
            {"name": "book.mp3", "format": "VBR MP3"},
            {"name": "book file.epub", "format": "EPUB"},
            {"format": "EPUB"},
        ]
    }
    assert archive_download_links("bk", metadata) == (
        "https://archive.org/download/bk/book.pdf",
        "https://archive.org/download/bk/book%20file.epub",
    )
    with pytest.raises(ProviderResponseInvalid):
        archive_download_links("bk", {"files": "nope"})


def test_archive_search_request_and_item() -> None:
    _, params = archive_search_request("rag", "zh", 10)
    assert params["q"] == "(rag) AND mediatype:texts AND language:(chi OR Chinese)"
    assert params["count"] == "100"
    item: dict[str, JsonValue] = {"identifier": "abc", "title": "T", "language": "Chinese"}
    candidate = parse_archive_item(item, ("https://archive.org/download/abc/a.pdf",), "zh")
    assert candidate is not None
    assert candidate.landing_url == "https://archive.org/details/abc"
    assert candidate.language == "zh"
    assert parse_archive_item({"title": "T"}, (), "zh") is None


def test_queries_use_book_queries_only() -> None:
    assert english_fixture_query().language_queries[0].academic_queries == ()
    assert russian_fixture_query().language_queries[0].book_queries
