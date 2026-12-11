from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin

from m11_staging_guard.contracts import ExtendedFetchResult
from m12_extended_access.contracts import AdapterSelectors
from m12_extended_access.driver import BrowserPage, BrowserStepError

HTTP_ERROR_FLOOR: int = 400
LINK_ATTRIBUTES: tuple[str, ...] = ("href",)
DOWNLOAD_ATTRIBUTES: tuple[str, ...] = ("href", "src")

type ChallengeGate = Callable[[BrowserPage], ExtendedFetchResult | None]
type PausePolicy = Callable[[], None]


@dataclass(frozen=True)
class StepRequest:
    selectors: AdapterSelectors
    identifier: str
    url: str


def open_checked(page: BrowserPage, url: str) -> int | None:
    status = page.open(url)
    if status is not None and status >= HTTP_ERROR_FLOOR:
        raise BrowserStepError.http_status(url, status)
    return status


class StepEngine:
    def __init__(self, page: BrowserPage, gate: ChallengeGate, pause: PausePolicy) -> None:
        self._page = page
        self._gate = gate
        self._pause = pause

    def run(self, request: StepRequest) -> ExtendedFetchResult:
        selectors = request.selectors
        stop = self._navigate(request.url)
        if stop is None and selectors.search_input is not None:
            stop = self._search(selectors, request.identifier)
        for selector_key, selector in (
            ("result_items", selectors.result_items),
            ("mirror_links", selectors.mirror_links),
        ):
            if stop is None and selector is not None:
                stop = self._follow_first_link(selector_key, selector)
        if stop is not None:
            return stop
        return self._download_result(selectors.download_link)

    def _navigate(self, url: str) -> ExtendedFetchResult | None:
        self._pause()
        open_checked(self._page, url)
        return self._gate(self._page)

    def _search(self, selectors: AdapterSelectors, identifier: str) -> ExtendedFetchResult | None:
        if selectors.search_input is None:
            return None
        if not self._page.has_match(selectors.search_input):
            raise BrowserStepError.no_match("search_input")
        self._pause()
        self._page.fill_and_submit(selectors.search_input, identifier, self._submit(selectors))
        return self._gate(self._page)

    def _submit(self, selectors: AdapterSelectors) -> str | None:
        button = selectors.submit_button
        if button is not None and self._page.has_match(button):
            return button
        return None

    def _follow_first_link(self, selector_key: str, selector: str) -> ExtendedFetchResult | None:
        link = self._page.first_attribute(selector, LINK_ATTRIBUTES)
        if link is None:
            raise BrowserStepError.no_match(selector_key)
        return self._navigate(urljoin(self._page.current_url(), link))

    def _download_result(self, selector: str) -> ExtendedFetchResult:
        link = self._page.first_attribute(selector, DOWNLOAD_ATTRIBUTES)
        if link is None:
            raise BrowserStepError.no_match("download_link")
        page_url = self._page.current_url()
        resolved_url = urljoin(page_url, link)
        return ExtendedFetchResult(
            status="resolved_url",
            resolved_url=resolved_url,
            cookies=self._page.cookies_for(resolved_url),
            request_headers=(("User-Agent", self._page.user_agent()), ("Referer", page_url)),
            detail="Download link found by the extended access steps",
        )
