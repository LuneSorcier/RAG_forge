import io
from pathlib import Path
from typing import TYPE_CHECKING, cast, override

from m13_content_extractor.ocr_engine import OcrPageRunner, OcrSession
from m13_content_extractor.pdf_extract import _extract_page_text

if TYPE_CHECKING:
    import pypdfium2


class _FakePilImage:
    def save(self, buf: io.BytesIO, fmt: str) -> None:
        _ = fmt
        buf.write(b"FAKEPNG")


class _FakeTextPage:
    def __init__(self, text: str) -> None:
        self._text = text
        self.closed = False

    def get_text_bounded(self) -> str:
        return self._text

    def close(self) -> None:
        self.closed = True


class _FakeBitmap:
    def __init__(self) -> None:
        self.closed = False

    def to_pil(self) -> _FakePilImage:
        return _FakePilImage()

    def close(self) -> None:
        self.closed = True


class _FakePdfPage:
    def __init__(self, text: str) -> None:
        self.textpage = _FakeTextPage(text)
        self.rendered = False

    def get_textpage(self) -> _FakeTextPage:
        return self.textpage

    def render(self, *, scale: float) -> _FakeBitmap:
        _ = scale
        self.rendered = True
        return _FakeBitmap()


class _FakeOcrRunner(OcrPageRunner):
    def __init__(self, *, available: bool, recognized_text: str) -> None:
        super().__init__(
            session=OcrSession(Path()),
            default_script="latin",
            language_hint=None,
            hint_from_record=False,
        )
        self._available = available
        self._recognized_text = recognized_text
        self.calls: list[bytes] = []

    @override
    def can_run(self) -> bool:
        return self._available

    @override
    def read_page(self, image_bytes: bytes) -> str:
        self.calls.append(image_bytes)
        return self._recognized_text


def test_garbled_cmap_triggers_ocr_even_when_shorter_than_garbled_text() -> None:
    garbled = ("\ufffd" * 300) + ("abc" * 50)
    page = _FakePdfPage(garbled)
    runner = _FakeOcrRunner(available=True, recognized_text="Clean recognized academic text.")
    text, used_ocr = _extract_page_text(cast("pypdfium2.PdfPage", page), 50, runner)
    assert used_ocr is True
    assert text == "Clean recognized academic text."
    assert page.rendered is True
    assert page.textpage.closed is True
    assert runner.calls == [b"FAKEPNG"]


def test_replacement_ratio_at_or_below_threshold_skips_ocr() -> None:
    borderline = ("\ufffd" * 20) + ("a" * 80)
    page = _FakePdfPage(borderline)
    runner = _FakeOcrRunner(available=True, recognized_text="Should not run")
    text, used_ocr = _extract_page_text(cast("pypdfium2.PdfPage", page), 50, runner)
    assert used_ocr is False
    assert text == borderline
    assert page.rendered is False
    assert runner.calls == []


def test_garbled_cmap_without_available_ocr_or_empty_ocr_returns_embedded() -> None:
    garbled = "\ufffd" * 120
    page_no_ocr = _FakePdfPage(garbled)
    unavailable = _FakeOcrRunner(available=False, recognized_text="Never called")
    text_no_ocr, used_no_ocr = _extract_page_text(
        cast("pypdfium2.PdfPage", page_no_ocr), 50, unavailable
    )
    assert used_no_ocr is False
    assert text_no_ocr == garbled
    assert unavailable.calls == []

    page_empty_ocr = _FakePdfPage(garbled)
    empty_runner = _FakeOcrRunner(available=True, recognized_text="   ")
    text_empty, used_empty = _extract_page_text(
        cast("pypdfium2.PdfPage", page_empty_ocr), 50, empty_runner
    )
    assert used_empty is False
    assert text_empty == garbled
    assert len(empty_runner.calls) == 1
