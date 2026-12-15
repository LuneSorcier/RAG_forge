from pathlib import Path

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import JsonValue, RuntimeOpenRequest
from m06_harvest_core.contracts import HarvestSettings, ProviderHttpError
from m07_scholarly.api import unpaywall_locator
from m07_scholarly.selftest.fake_http import FakeHttpClient, HttpCall


def test_unpaywall_returns_deduplicated_pdf_link_for_plos_one(tmp_path: Path) -> None:
    pdf_url = "https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.0000308&type=printable"
    article_url = "https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0000308"
    payload: JsonValue = {
        "doi": "10.1371/journal.pone.0000308",
        "is_oa": True,
        "best_oa_location": {
            "url": article_url,
            "url_for_pdf": pdf_url,
            "is_best": True,
        },
        "oa_locations": [
            {
                "url": article_url,
                "url_for_pdf": pdf_url,
                "is_best": True,
            }
        ],
    }
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        write_section(context, "harvest", HarvestSettings(contact_email="oa@uni.example"))
        locator = unpaywall_locator(context)
        http = FakeHttpClient(json_responder=lambda _call: payload)
        links = locator.locate("https://doi.org/10.1371/journal.pone.0000308", http)

    assert links == (pdf_url, article_url)
    assert http.calls[0].url == "https://api.unpaywall.org/v2/10.1371/journal.pone.0000308"
    assert http.calls[0].secret_params == {"email": "oa@uni.example"}


def test_unpaywall_skips_without_email_and_handles_not_found(tmp_path: Path) -> None:
    def raise_not_found(call: HttpCall) -> JsonValue:
        raise ProviderHttpError(404, call.url)

    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        unconfigured = unpaywall_locator(context)
        idle_http = FakeHttpClient(json_responder=lambda _call: {})
        empty_links = unconfigured.locate("10.1371/journal.pone.0000308", idle_http)

        write_section(context, "harvest", HarvestSettings(contact_email="oa@uni.example"))
        configured = unpaywall_locator(context)
        not_found_http = FakeHttpClient(json_responder=raise_not_found)
        missing_links = configured.locate("10.1371/missing", not_found_http)
        closed_http = FakeHttpClient(json_responder=lambda _call: {"is_oa": False})
        closed_links = configured.locate("10.1371/closed", closed_http)
        log_text = context.logger.log_file.read_text(encoding="utf-8")

    assert empty_links == ()
    assert idle_http.calls == []
    assert "unpaywall_skipped_unconfigured" in log_text
    assert missing_links == ()
    assert closed_links == ()


def _three_tier_unpaywall_payload() -> JsonValue:
    doi_loc: JsonValue = {
        "host_type": "publisher",
        "url": "https://doi.org/10.1000/example",
        "url_for_pdf": None,
    }
    return {
        "doi": "10.1000/example",
        "is_oa": True,
        "best_oa_location": doi_loc,
        "oa_locations": [
            doi_loc,
            {
                "host_type": "publisher",
                "url": "https://publisher.example/articles/1",
                "url_for_pdf": None,
            },
            {
                "host_type": "repository",
                "url": "https://repo.uni.example/handle/1",
                "url_for_landing_page": "https://repo.uni.example/handle/1",
                "url_for_pdf": None,
            },
            {
                "host_type": "repository",
                "url": "https://pmc.example/articles/PMC1/pdf",
                "url_for_pdf": "https://pmc.example/articles/PMC1/pdf",
                "url_for_landing_page": "https://pmc.example/articles/PMC1",
            },
            {
                "host_type": "publisher",
                "url": "https://dx.doi.org/10.1000/example",
                "url_for_pdf": None,
            },
        ],
    }


def test_unpaywall_orders_pdf_repository_non_doi_and_doi_last(tmp_path: Path) -> None:
    payload = _three_tier_unpaywall_payload()
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        write_section(context, "harvest", HarvestSettings(contact_email="oa@uni.example"))
        locator = unpaywall_locator(context)
        http = FakeHttpClient(json_responder=lambda _call: payload)
        links = locator.locate("10.1000/example", http)

    assert links == (
        "https://pmc.example/articles/PMC1/pdf",
        "https://repo.uni.example/handle/1",
        "https://pmc.example/articles/PMC1",
        "https://publisher.example/articles/1",
        "https://doi.org/10.1000/example",
        "https://dx.doi.org/10.1000/example",
    )


def test_unpaywall_keeps_repository_fallback_alongside_publisher_pdf(tmp_path: Path) -> None:
    pub_loc: JsonValue = {
        "host_type": "publisher",
        "url_for_pdf": "https://publisher.example/paper.pdf",
        "url": "https://doi.org/10.1000/paper",
    }
    payload: JsonValue = {
        "doi": "10.1000/paper",
        "is_oa": True,
        "best_oa_location": pub_loc,
        "oa_locations": [
            pub_loc,
            {
                "host_type": "repository",
                "url_for_landing_page": "https://repo.uni.example/items/9",
                "url": "https://repo.uni.example/items/9",
            },
        ],
    }
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        write_section(context, "harvest", HarvestSettings(contact_email="oa@uni.example"))
        locator = unpaywall_locator(context)
        http = FakeHttpClient(json_responder=lambda _call: payload)
        links = locator.locate("10.1000/paper", http)

    assert links == (
        "https://publisher.example/paper.pdf",
        "https://repo.uni.example/items/9",
        "https://doi.org/10.1000/paper",
    )
