from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import JsonValue, LanguageCode, RuntimeOpenRequest
from m06_harvest_core.api import run_harvest
from m06_harvest_core.contracts import (
    HarvestProvider,
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
    ProviderResponseInvalid,
)
from m08_books_archives.api import book_archive_providers

GOOGLE_BOOKS_URL: str = "https://www.googleapis.com/books/v1/volumes"
DOAB_OAPEN_URL: str = "https://library.oapen.org/rest/search"


class SpyJsonHttp(PoliteHttpClient):
    def __init__(self, responses: Mapping[str, JsonValue]) -> None:
        self._responses = dict(responses)
        self.calls: list[tuple[str, dict[str, str], dict[str, str] | None]] = []

    @override
    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = secret_params
        recorded_headers = None if headers is None else dict(headers)
        self.calls.append((url, dict(params), recorded_headers))
        return self._responses[url]

    @override
    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        _ = (params, headers, secret_params)
        raise ProviderResponseInvalid(url)

    @override
    def post_json(
        self, url: str, body: Mapping[str, JsonValue], headers: Mapping[str, str] | None = None
    ) -> JsonValue:
        _ = (body, headers)
        raise ProviderResponseInvalid(url)

    @override
    def post_form(
        self, url: str, form: Mapping[str, str], headers: Mapping[str, str] | None = None
    ) -> JsonValue:
        _ = (form, headers)
        raise ProviderResponseInvalid(url)


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def _provider(context: RuntimeContext, name: str) -> HarvestProvider:
    return next(item for item in book_archive_providers(context) if item.name == name)


def _book_query(
    terms: tuple[str, ...],
    language: LanguageCode = "en",
    limit: int = 5,
    canonical_works: tuple[str, ...] = (),
) -> HarvestQuery:
    groups = (
        (
            LanguageQueries(
                language=language, academic_queries=(), book_queries=terms, web_queries=()
            ),
        )
        if terms
        else ()
    )
    return HarvestQuery(
        topic_slug="sociocracy",
        language_queries=groups,
        max_candidates_per_provider_language=limit,
        canonical_work_queries=canonical_works,
    )


def _google_books_open_volume() -> dict[str, JsonValue]:
    return {
        "id": "vol-1",
        "volumeInfo": {
            "title": "Many Voices One Song",
            "subtitle": "Shared Power with Sociocracy",
            "authors": ["Ted J. Rau", "Jerry Koch-Gonzalez"],
            "publishedDate": "2018-08-01",
            "description": "<p>Comprehensive <b>manual</b> on sociocracy.</p>",
            "industryIdentifiers": [
                {"type": "ISBN_10", "identifier": "1-949183-00-6"},
                {"type": "ISBN_13", "identifier": "978-1-949183-00-9"},
            ],
            "language": "en",
            "infoLink": "https://books.google.com/books?id=vol-1",
        },
        "accessInfo": {
            "pdf": {
                "isAvailable": True,
                "downloadLink": "https://books.google.com/books/download/vol-1.pdf",
            },
            "epub": {
                "isAvailable": True,
                "downloadLink": "https://books.google.com/books/download/vol-1.epub",
                "acsTokenLink": "https://books.google.com/books/download/drm.acsm",
            },
        },
    }


def _google_books_drm_volume() -> dict[str, JsonValue]:
    return {
        "id": "vol-2",
        "volumeInfo": {
            "title": "DRM Only Book",
            "authors": ["Jane Author"],
            "publishedDate": "2020",
            "infoLink": "https://books.google.com/books?id=vol-2",
        },
        "accessInfo": {
            "pdf": {
                "isAvailable": False,
                "downloadLink": "https://books.google.com/books/download/blocked.pdf",
            },
            "epub": {
                "isAvailable": True,
                "acsTokenLink": "https://books.google.com/books/download/drm-only.acsm",
            },
        },
        "searchInfo": {"textSnippet": "Fallback snippet text."},
    }


def _google_books_payload() -> JsonValue:
    return {
        "kind": "books#volumes",
        "totalItems": 2,
        "items": [_google_books_open_volume(), _google_books_drm_volume()],
    }


def _oapen_bitstreams() -> list[JsonValue]:
    return [
        {
            "name": "cover.jpg",
            "bundleName": "THUMBNAIL",
            "mimeType": "image/jpeg",
            "retrieveLink": "/bitstream/handle/20.500.12657/54321/cover.jpg",
        },
        {
            "name": "book.epub",
            "bundleName": "ORIGINAL",
            "mimeType": "application/epub+zip",
            "retrieveLink": "/bitstream/handle/20.500.12657/54321/book.epub",
        },
        {
            "name": "book.pdf",
            "bundleName": "ORIGINAL",
            "mimeType": "application/pdf",
            "retrieveLink": "/bitstream/handle/20.500.12657/54321/book.pdf",
        },
    ]


def _oapen_payload() -> JsonValue:
    return [
        {
            "uuid": "item-1",
            "name": "Fallback Name",
            "handle": "20.500.12657/54321",
            "metadata": [
                {"key": "dc.title", "value": "Democratic Governance in Practice"},
                {"key": "dc.contributor.author", "value": "Buck, John"},
                {"key": "dc.contributor.author", "value": "Villines, Sharon"},
                {"key": "dc.date.issued", "value": "2022-05-10"},
                {"key": "dc.identifier.isbn", "value": "978-3-030-99999-5"},
                {
                    "key": "oapen.identifier.doi",
                    "value": "https://doi.org/10.1007/978-3-030-99999-5",
                },
                {"key": "dc.description.abstract", "value": "<p>Open access governance book.</p>"},
                {"key": "dc.language", "value": "English"},
                {"key": "dc.rights.uri", "value": "https://creativecommons.org/licenses/by/4.0/"},
            ],
            "bitstreams": _oapen_bitstreams(),
        }
    ]


def test_google_books_parses_metadata_and_open_downloads(context: RuntimeContext) -> None:
    provider = _provider(context, "google_books")
    http = SpyJsonHttp({GOOGLE_BOOKS_URL: _google_books_payload()})
    batch = run_harvest(context, _book_query(("sociocracy",), "en", limit=5), (provider,), http)
    assert batch.provider_statuses[0].status == "ok"
    assert len(batch.candidates) == 2
    first, second = batch.candidates
    assert first.provider_name == "google_books"
    assert first.source_kind == "book"
    assert first.title == "Many Voices One Song: Shared Power with Sociocracy"
    assert first.authors == ("Ted J. Rau", "Jerry Koch-Gonzalez")
    assert first.publication_year == 2018
    assert first.isbn == "9781949183009"
    assert first.abstract_or_snippet == "Comprehensive manual on sociocracy."
    assert first.landing_url == "https://books.google.com/books?id=vol-1"
    assert first.open_download_urls == (
        "https://books.google.com/books/download/vol-1.pdf",
        "https://books.google.com/books/download/vol-1.epub",
    )
    assert first.language == "en"
    assert first.language_from_record is True
    assert second.open_download_urls == ()
    assert second.abstract_or_snippet == "Fallback snippet text."
    assert http.calls[0][0] == GOOGLE_BOOKS_URL
    assert http.calls[0][1]["langRestrict"] == "en"
    assert http.calls[0][1]["maxResults"] == "5"


def test_google_books_handles_zero_items_and_rejects_bad_payloads(
    context: RuntimeContext,
) -> None:
    provider = _provider(context, "google_books")
    empty_http = SpyJsonHttp({GOOGLE_BOOKS_URL: {"kind": "books#volumes", "totalItems": 0}})
    empty_batch = run_harvest(context, _book_query(("sociocracy",)), (provider,), empty_http)
    assert empty_batch.provider_statuses[0].status == "ok"
    assert empty_batch.candidates == ()
    bad_payloads: tuple[JsonValue, ...] = ("not-a-dict", {}, {"items": "not-a-list"})
    for bad in bad_payloads:
        bad_http = SpyJsonHttp({GOOGLE_BOOKS_URL: bad})
        bad_batch = run_harvest(context, _book_query(("sociocracy",)), (provider,), bad_http)
        assert bad_batch.provider_statuses[0].status == "error"


def test_doab_oapen_parses_metadata_doi_isbn_and_bitstreams(context: RuntimeContext) -> None:
    provider = _provider(context, "doab_oapen")
    http = SpyJsonHttp({DOAB_OAPEN_URL: _oapen_payload()})
    batch = run_harvest(context, _book_query(("sociocracy",), "en", limit=5), (provider,), http)
    assert batch.provider_statuses[0].status == "ok"
    assert len(batch.candidates) == 1
    book = batch.candidates[0]
    assert book.provider_name == "doab_oapen"
    assert book.source_kind == "book"
    assert book.title == "Democratic Governance in Practice"
    assert book.authors == ("Buck, John", "Villines, Sharon")
    assert book.publication_year == 2022
    assert book.isbn == "9783030999995"
    assert book.doi == "10.1007/978-3-030-99999-5"
    assert book.landing_url == "https://library.oapen.org/handle/20.500.12657/54321"
    assert book.open_download_urls == (
        "https://library.oapen.org/bitstream/handle/20.500.12657/54321/book.pdf",
        "https://library.oapen.org/bitstream/handle/20.500.12657/54321/book.epub",
    )
    assert book.abstract_or_snippet == "Open access governance book."
    assert book.license_label == "https://creativecommons.org/licenses/by/4.0/"
    assert book.language == "en"
    assert book.language_from_record is True
    assert http.calls[0][1]["expand"] == "metadata,bitstreams"
    assert http.calls[0][2] == {"Accept": "application/json"}


def test_doab_oapen_accepts_wrapped_results_and_rejects_bad_payloads(
    context: RuntimeContext,
) -> None:
    provider = _provider(context, "doab_oapen")
    wrapped_http = SpyJsonHttp({DOAB_OAPEN_URL: {"results": _oapen_payload()}})
    wrapped_batch = run_harvest(context, _book_query(("sociocracy",)), (provider,), wrapped_http)
    assert wrapped_batch.provider_statuses[0].status == "ok"
    assert len(wrapped_batch.candidates) == 1
    bad_payloads: tuple[JsonValue, ...] = ("junk", {}, {"results": "bad"})
    for bad in bad_payloads:
        bad_http = SpyJsonHttp({DOAB_OAPEN_URL: bad})
        bad_batch = run_harvest(context, _book_query(("sociocracy",)), (provider,), bad_http)
        assert bad_batch.provider_statuses[0].status == "error"
