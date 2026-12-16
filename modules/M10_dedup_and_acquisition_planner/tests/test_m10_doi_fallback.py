from collections.abc import Iterator
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m10_acquisition_planner.selftest.builders import ListLocator, candidate, lenient, plan_for


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as opened:
        yield opened


def test_doi_with_existing_open_pdf_link_gets_tier3_doi_fallback(
    context: RuntimeContext,
) -> None:
    lenient(context)
    locator = ListLocator(lambda _doi: ())
    item = candidate(
        "Korean Sea Pineapple Study",
        "http://ocean.kisti.re.kr/article/575",
        doi="10.5657/kfas.2013.0575",
        open_download_urls=("http://ocean.kisti.re.kr/downfile/kfas_575.pdf",),
    )
    plan = plan_for(context, (item,), locator=locator)
    assert locator.calls == []
    assert [(link.url, link.channel) for link in plan.items[0].download_links] == [
        ("http://ocean.kisti.re.kr/downfile/kfas_575.pdf", "open_link"),
        ("https://doi.org/10.5657/kfas.2013.0575", "open_access_locator"),
    ]


def test_doi_with_non_pdf_open_link_gets_tier3_doi_fallback(context: RuntimeContext) -> None:
    lenient(context)
    locator = ListLocator(lambda _doi: ())
    item = candidate(
        "Korean Sea Pineapple Ecology",
        "http://ocean.kisti.re.kr/article/18",
        doi="10.5657/kfas.2013.0018",
        open_download_urls=("http://ocean.kisti.re.kr/article/18",),
    )
    plan = plan_for(context, (item,), locator=locator)
    assert locator.calls == ["10.5657/kfas.2013.0018"]
    assert [(link.url, link.channel) for link in plan.items[0].download_links] == [
        ("http://ocean.kisti.re.kr/article/18", "open_link"),
        ("https://doi.org/10.5657/kfas.2013.0018", "open_access_locator"),
    ]


def test_zero_link_paywalled_doi_remains_empty(context: RuntimeContext) -> None:
    lenient(context)
    locator = ListLocator(lambda _doi: ())
    item = candidate(
        "Paywalled Journal Article",
        "https://publisher.example/article/99",
        doi="10.1000/paywalled",
        open_download_urls=(),
    )
    plan = plan_for(context, (item,), locator=locator)
    assert locator.calls == ["10.1000/paywalled"]
    assert plan.items[0].download_links == ()


def test_existing_doi_or_dx_doi_link_not_duplicated(context: RuntimeContext) -> None:
    lenient(context)
    locator = ListLocator(lambda _doi: ())
    items = (
        candidate(
            "Already Has DOI Org",
            "https://repo.edu/dup",
            doi="10.1000/dup",
            open_download_urls=(
                "https://doi.org/10.1000/dup",
                "https://repo.edu/dup.pdf",
            ),
        ),
        candidate(
            "Already Has Dx DOI Org",
            "https://repo.edu/dx",
            doi="10.1000/dx",
            open_download_urls=(
                "https://dx.doi.org/10.1000/dx",
                "https://repo.edu/dx.pdf",
            ),
        ),
    )
    plan = plan_for(context, items, locator=locator)
    by_doi = {entry.doi: entry for entry in plan.items}
    assert [(link.url, link.channel) for link in by_doi["10.1000/dup"].download_links] == [
        ("https://repo.edu/dup.pdf", "open_link"),
        ("https://doi.org/10.1000/dup", "open_link"),
    ]
    assert [(link.url, link.channel) for link in by_doi["10.1000/dx"].download_links] == [
        ("https://repo.edu/dx.pdf", "open_link"),
        ("https://dx.doi.org/10.1000/dx", "open_link"),
    ]


def test_loopback_only_demo_source_does_not_get_external_doi_fallback(
    context: RuntimeContext,
) -> None:
    lenient(context)
    locator = ListLocator(lambda _doi: ())
    item = candidate(
        "Offline Demo Portal",
        "https://doi.org/10.5555/rag-forge-demo.4",
        doi="10.5555/rag-forge-demo.4",
        open_download_urls=("http://127.0.0.1:40001/demo-kit/source-4.pdf",),
    )
    plan = plan_for(context, (item,), locator=locator)
    assert [(link.url, link.channel) for link in plan.items[0].download_links] == [
        ("http://127.0.0.1:40001/demo-kit/source-4.pdf", "open_link"),
    ]
