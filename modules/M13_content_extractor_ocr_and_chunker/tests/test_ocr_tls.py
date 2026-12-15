import ssl

import httpx
import pytest

from m13_content_extractor.ocr_store import _download_specs


def test_ocr_store_uses_truststore_when_no_client_passed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded_verify: list[object] = []
    real_client = httpx.Client

    def _fake_client(*args: object, **kwargs: object) -> httpx.Client:
        _ = args
        recorded_verify.append(kwargs.get("verify"))
        return real_client(transport=httpx.MockTransport(lambda _req: httpx.Response(200)))

    monkeypatch.setattr(httpx, "Client", _fake_client)
    _download_specs([], None)
    assert len(recorded_verify) == 1
    ssl_ctx = recorded_verify[0]
    assert isinstance(ssl_ctx, ssl.SSLContext)
    assert ssl_ctx.verify_mode == ssl.CERT_REQUIRED
    assert type(ssl_ctx).__module__.startswith("truststore")
