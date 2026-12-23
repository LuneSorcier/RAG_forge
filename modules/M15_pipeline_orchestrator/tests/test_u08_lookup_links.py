import pytest

from m15_pipeline.lookup_links import WorkIdentity, lookup_links, valid_doi, valid_isbn


def test_book_with_isbn_gets_catalog_links() -> None:
    links = lookup_links(
        WorkIdentity(title="Many Voices One Song", source_kind="book", isbn="9781949183009")
    )
    assert links == (
        "https://search.worldcat.org/isbn/9781949183009",
        "https://openlibrary.org/isbn/9781949183009",
        "https://books.google.com/books?vid=ISBN9781949183009",
    )


def test_book_without_isbn_gets_title_searches() -> None:
    links = lookup_links(
        WorkIdentity(title="We the People", source_kind="book", authors=("John Buck",))
    )
    assert links == (
        "https://search.worldcat.org/search?q=We+the+People+John+Buck",
        "https://openlibrary.org/search?q=We+the+People+John+Buck",
        "https://www.google.com/search?tbm=bks&q=We+the+People+John+Buck",
    )


def test_paper_gets_doi_arxiv_and_landing_links_without_duplicates() -> None:
    links = lookup_links(
        WorkIdentity(
            title="Consent",
            source_kind="academic_paper",
            doi="10.1000/a<b>",
            arxiv_id="2510.21831",
            urls=(
                "https://arxiv.org/abs/2510.21831",
                "javascript:alert(1)",
                "https://example.org/a paper",
                "https://example.org/landing",
            ),
        )
    )
    assert links == (
        "https://doi.org/10.1000/a%3Cb%3E",
        "https://arxiv.org/abs/2510.21831",
        "https://example.org/landing",
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("978-1-949183-00-9", "9781949183009"),
        ("1-949183-00-9", "9781949183009"),
        ("080442957X", "9780804429573"),
        ("9781949183000", None),
        ("1949183000", None),
        ("not-an-isbn", None),
        (None, None),
    ],
)
def test_isbn_checksum_decides(raw: str | None, expected: str | None) -> None:
    assert valid_isbn(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("10.1000/ABC", "10.1000/abc"),
        ("https://doi.org/10.1000/abc", "10.1000/abc"),
        ("doi:10.1000/abc", "10.1000/abc"),
        ("11.1000/abc", None),
        ("10.1000/a b", None),
        (None, None),
    ],
)
def test_doi_shape_decides(raw: str | None, expected: str | None) -> None:
    assert valid_doi(raw) == expected


def test_unverifiable_identifiers_never_reach_a_link() -> None:
    links = lookup_links(
        WorkIdentity(title="Broken", source_kind="book", isbn="9781949183000", doi="nope")
    )
    assert not any("isbn/" in link or "doi.org" in link for link in links)
    assert len(links) == 3


@pytest.mark.parametrize(
    "address", ["https://[::1", "https://", "https:///landing", "http://example.org:99999/a"]
)
def test_malformed_web_addresses_never_become_links(address: str) -> None:
    good = "https://example.org/landing"
    links = lookup_links(
        WorkIdentity(title="Consent", source_kind="web_page", urls=(address, good))
    )
    assert links == (good,)
