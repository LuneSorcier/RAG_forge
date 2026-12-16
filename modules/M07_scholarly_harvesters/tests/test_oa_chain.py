from pathlib import Path

import pytest

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import JsonValue, RuntimeOpenRequest
from m06_harvest_core.contracts import HarvestSettings, ProviderHttpError
from m07_scholarly.api import open_access_locator, unpaywall_locator
from m07_scholarly.oa_chain import CompositeOpenAccessLocator, OpenAlexDoiLocator
from m07_scholarly.selftest.fake_http import FakeHttpClient, HttpCall
from m07_scholarly.unpaywall import UnpaywallLocator


def _zenodo_openalex_payload() -> JsonValue:
    return {
        "id": "https://openalex.org/W999999",
        "doi": "https://doi.org/10.5281/zenodo.1234567",
        "open_access": {"is_oa": True, "oa_url": "https://zenodo.org/records/1234567"},
        "best_oa_location": {
            "is_oa": True,
            "pdf_url": "https://zenodo.org/records/1234567/files/paper.pdf",
            "landing_page_url": "https://zenodo.org/records/1234567",
        },
        "locations": [
            {
                "is_oa": False,
                "pdf_url": "https://closed.example/locked.pdf",
                "landing_page_url": "https://closed.example/paywall",
            },
            {
                "is_oa": True,
                "pdf_url": "https://repo.example/mirror.pdf",
                "landing_page_url": "https://repo.example/handle/1",
            },
            {
                "is_oa": True,
                "pdf_url": "javascript:alert(1)",
                "landing_page_url": "https://zenodo.org/records/1234567",
            },
        ],
    }


def test_openalex_doi_locator_extracts_pdfs_before_oa_landing_and_hides_email(
    tmp_path: Path,
) -> None:
    email = "secret+oa@uni.example"
    payload = _zenodo_openalex_payload()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        locator = OpenAlexDoiLocator(email, ctx.logger)
        http = FakeHttpClient(json_responder=lambda _call: payload)
        links = locator.locate("https://doi.org/10.5281/zenodo.1234567", http)
        log_text = ctx.logger.log_file.read_text(encoding="utf-8")

    assert links == (
        "https://zenodo.org/records/1234567/files/paper.pdf",
        "https://repo.example/mirror.pdf",
        "https://zenodo.org/records/1234567",
        "https://repo.example/handle/1",
    )
    assert http.calls[0].url == "https://api.openalex.org/works/doi:10.5281/zenodo.1234567"
    assert http.calls[0].secret_params == {"mailto": email}
    assert email not in log_text
    assert "secret%2Boa%40uni.example" not in log_text
    assert "openalex_doi_lookup_completed" in log_text


def test_openalex_doi_locator_swallows_404_and_propagates_500(tmp_path: Path) -> None:
    def _raise_404(call: HttpCall) -> JsonValue:
        raise ProviderHttpError(404, call.url)

    def _raise_500(call: HttpCall) -> JsonValue:
        raise ProviderHttpError(500, call.url)

    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        locator = OpenAlexDoiLocator("", ctx.logger)
        http_404 = FakeHttpClient(json_responder=_raise_404)
        assert locator.locate("10.5281/zenodo.missing", http_404) == ()
        assert http_404.calls[0].secret_params == {}
        with pytest.raises(ProviderHttpError):
            locator.locate("10.5281/zenodo.boom", FakeHttpClient(json_responder=_raise_500))
        log_text = ctx.logger.log_file.read_text(encoding="utf-8")

    assert "openalex_doi_lookup_not_found" in log_text


def _unpaywall_hit_payload() -> JsonValue:
    return {
        "is_oa": True,
        "best_oa_location": {
            "url_for_pdf": "https://unpaywall.example/direct.pdf",
            "url": "https://unpaywall.example/landing",
        },
        "oa_locations": [],
    }


def test_composite_locator_short_circuits_and_falls_back_on_unpaywall_miss(
    tmp_path: Path,
) -> None:
    openalex_payload = _zenodo_openalex_payload()
    unpaywall_hit = _unpaywall_hit_payload()

    def _fallback_responder(call: HttpCall) -> JsonValue:
        if "api.unpaywall.org" in call.url:
            raise ProviderHttpError(404, call.url)
        return openalex_payload

    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        composite = CompositeOpenAccessLocator(
            (
                UnpaywallLocator("oa@uni.example", ctx.logger),
                OpenAlexDoiLocator("oa@uni.example", ctx.logger),
            ),
            ctx.logger,
        )
        hit_http = FakeHttpClient(json_responder=lambda _call: unpaywall_hit)
        hit_links = composite.locate("10.1000/hit", hit_http)
        assert hit_links == (
            "https://unpaywall.example/direct.pdf",
            "https://unpaywall.example/landing",
        )
        assert len(hit_http.calls) == 1

        miss_http = FakeHttpClient(json_responder=_fallback_responder)
        fallback_links = composite.locate("10.5281/zenodo.1234567", miss_http)
        log_text = ctx.logger.log_file.read_text(encoding="utf-8")

    assert fallback_links[0] == "https://zenodo.org/records/1234567/files/paper.pdf"
    assert len(miss_http.calls) == 2
    assert "api.unpaywall.org" in miss_http.calls[0].url
    assert "api.openalex.org/works/doi:10.5281/zenodo.1234567" in miss_http.calls[1].url
    assert "oa_locator_fallback_succeeded" in log_text


def test_factory_wires_composite_locator_and_preserves_unconfigured_unpaywall(
    tmp_path: Path,
) -> None:
    openalex_payload = _zenodo_openalex_payload()

    def _unpaywall_404_openalex_ok(call: HttpCall) -> JsonValue:
        if "api.unpaywall.org" in call.url:
            raise ProviderHttpError(404, call.url)
        return openalex_payload

    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        idle_http = FakeHttpClient(json_responder=lambda _call: openalex_payload)
        assert unpaywall_locator(ctx).locate("10.5281/zenodo.1234567", idle_http) == ()
        assert idle_http.calls == []

        chain_http = FakeHttpClient(json_responder=_unpaywall_404_openalex_ok)
        chain_links = open_access_locator(ctx).locate("10.5281/zenodo.1234567", chain_http)
        assert chain_links[0] == "https://zenodo.org/records/1234567/files/paper.pdf"
        assert len(chain_http.calls) == 1
        assert "api.openalex.org/works/doi:10.5281/zenodo.1234567" in chain_http.calls[0].url

        write_section(ctx, "harvest", HarvestSettings(contact_email="oa@uni.example"))
        configured_http = FakeHttpClient(json_responder=_unpaywall_404_openalex_ok)
        configured_links = unpaywall_locator(ctx).locate("10.5281/zenodo.1234567", configured_http)
        assert configured_links[0] == "https://zenodo.org/records/1234567/files/paper.pdf"
        assert len(configured_http.calls) == 2
