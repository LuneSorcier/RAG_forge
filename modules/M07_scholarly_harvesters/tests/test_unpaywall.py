from pathlib import Path

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import JsonValue, RuntimeOpenRequest
from m06_harvest_core.contracts import HarvestSettings, ProviderHttpError
from m07_scholarly.api import unpaywall_locator
from m07_scholarly.selftest.fake_http import FakeHttpClient, HttpCall


def test_unpaywall_returns_deduplicated_pdf_link_for_plos_one(tmp_path: Path) -> None:
    pdf_url = "https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.0000308&type=printable"
    payload: JsonValue = {
        "doi": "10.1371/journal.pone.0000308",
        "is_oa": True,
        "best_oa_location": {
            "url": "https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0000308",
            "url_for_pdf": pdf_url,
            "is_best": True,
        },
        "oa_locations": [
            {
                "url": "https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0000308",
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

    assert links == (pdf_url,)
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
