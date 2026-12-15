from m10_acquisition_planner.identifiers import (
    is_pdf_link,
    normalize_arxiv,
    normalize_doi,
    normalize_isbn,
    ordered_links,
    url_fingerprint,
)
from m10_acquisition_planner.merging import deduplicate
from m10_acquisition_planner.selftest.dataset import recorded

OPENALEX = ("openalex", 1)
WEB = ("web_search", 13)


def test_normalize_doi_strips_prefixes_and_lowercases() -> None:
    assert normalize_doi("https://dx.doi.org/10.1000/ABC") == "10.1000/abc"
    assert normalize_doi("doi:10.1/X") == "10.1/x"
    assert normalize_doi("  ") is None
    assert normalize_doi(None) is None


def test_normalize_isbn_converts_isbn10() -> None:
    assert normalize_isbn("0-306-40615-2") == "9780306406157"
    assert normalize_isbn("978-0-306-40615-7") == "9780306406157"
    assert normalize_isbn("12345") is None


def test_normalize_arxiv_removes_version() -> None:
    assert normalize_arxiv("arXiv:2101.00001v3") == "2101.00001"
    assert normalize_arxiv(None) is None


def test_url_fingerprint_ignores_scheme_host_prefix_query_and_slash() -> None:
    first = url_fingerprint("https://www.Example.org/a%20b/?utm_source=mail&fbclid=abc#frag")
    second = url_fingerprint("http://m.example.org/a b")
    assert first == second == "example.org/a b"
    assert url_fingerprint("not a url") is None


def test_url_fingerprint_preserves_sorted_non_tracking_query_params() -> None:
    assert url_fingerprint("https://site.org/read?id=1") != url_fingerprint(
        "https://site.org/read?id=2"
    )
    assert url_fingerprint("https://site.org/read?article=10") != url_fingerprint(
        "https://site.org/read?article=20"
    )
    assert url_fingerprint("https://site.org/read?p=1") != url_fingerprint(
        "https://site.org/read?p=2"
    )
    assert url_fingerprint("https://site.org/read?v=abc") != url_fingerprint(
        "https://site.org/read?v=xyz"
    )
    noisy = url_fingerprint("https://site.org/read?p=10&article=2&utm_medium=web&ref=home")
    clean = url_fingerprint(
        "https://site.org/read?article=2&p=10&si=xyz&gclid=1&mc_cid=2&mc_eid=3&source=nav&fbclid=9"
    )
    assert noisy == clean == "site.org/read?article=2&p=10"


def test_ordered_links_three_tier_priority() -> None:
    urls = (
        "https://doi.org/10.1000/a",
        "https://pmc.example/articles/PMC1",
        "https://a.org/paper.pdf",
        "https://dx.doi.org/10.1000/a",
        "https://arxiv.org/pdf/2401.00001",
        "https://linkinghub.elsevier.com/retrieve/pii/S1",
        "https://repo.example/handle/1",
        "https://dspace.edu/bitstreams/99/content",
        "https://uni.edu/download/paper-1",
        "https://a.org/paper.pdf",
    )
    assert ordered_links(urls) == (
        "https://a.org/paper.pdf",
        "https://arxiv.org/pdf/2401.00001",
        "https://dspace.edu/bitstreams/99/content",
        "https://uni.edu/download/paper-1",
        "https://pmc.example/articles/PMC1",
        "https://repo.example/handle/1",
        "https://doi.org/10.1000/a",
        "https://dx.doi.org/10.1000/a",
        "https://linkinghub.elsevier.com/retrieve/pii/S1",
    )
    assert is_pdf_link("https://dspace.edu/bitstreams/99/content")
    assert is_pdf_link("https://uni.edu/download/paper-1")
    assert not is_pdf_link("https://mirror.example.org/s1/download")


def test_is_pdf_link() -> None:
    assert is_pdf_link("https://x.org/paper.PDF?download=1")
    assert is_pdf_link("https://arxiv.org/pdf/2101.00001")
    assert not is_pdf_link("https://x.org/view")


def test_merging_is_transitive_and_prefers_lowest_rank() -> None:
    first = recorded(WEB, "Web title", "https://a.org/1").model_copy(update={"doi": "10.1/x"})
    second = recorded(OPENALEX, "Scholarly title", "https://b.org/2").model_copy(
        update={
            "doi": "10.1/X",
            "arxiv_id": "1234.5678v2",
            "open_download_urls": ("https://b.org/v",),
        }
    )
    third = recorded(WEB, "Third", "https://c.org/3").model_copy(
        update={"arxiv_id": "1234.5678", "open_download_urls": ("https://c.org/f.pdf",)}
    )
    merged = deduplicate((first, second, third))
    assert len(merged) == 1
    source = merged[0]
    assert source.canonical_id == "doi:10.1/x"
    assert source.title == "Scholarly title"
    assert source.arxiv_id == "1234.5678"
    assert tuple(link.url for link in source.download_links) == (
        "https://c.org/f.pdf",
        "https://b.org/v",
    )
    assert source.providers == ("web_search", "openalex")


def test_url_only_identity_and_language_preference() -> None:
    guessed = recorded(WEB, "Page", "https://www.site.org/page/").model_copy(
        update={"language": "de", "language_from_record": False}
    )
    stated = recorded(WEB, "Page", "https://site.org/page").model_copy(
        update={"language": "fr", "language_from_record": True}
    )
    merged = deduplicate((guessed, stated))
    assert len(merged) == 1
    assert merged[0].canonical_id.startswith("url:")
    assert len(merged[0].canonical_id) == len("url:") + 16
    assert (merged[0].language, merged[0].language_from_record) == ("fr", True)


def test_isbn_identity_when_no_doi() -> None:
    book = recorded(OPENALEX, "Book", "https://b.org/x").model_copy(update={"isbn": "0306406152"})
    assert deduplicate((book,))[0].canonical_id == "isbn:9780306406157"
