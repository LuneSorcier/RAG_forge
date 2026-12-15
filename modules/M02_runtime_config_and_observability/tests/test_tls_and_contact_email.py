import json
import ssl
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from m02_runtime.api import FakeClock, build_tls_ssl_context, redact_contact_email
from m02_runtime.contracts import EphemeralContactEmail, normalize_contact_email
from m02_runtime.run_logger import open_run_logger


class _EmailHolder(BaseModel, frozen=True, extra="forbid"):
    contact_email: EphemeralContactEmail = None


def test_build_tls_ssl_context_uses_truststore() -> None:
    ctx = build_tls_ssl_context()
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True
    assert type(ctx).__module__.startswith("truststore")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, ""),
        ("", ""),
        ("   \t ", ""),
        ("  alice+tag@sub.example.org  ", "alice+tag@sub.example.org"),
    ],
)
def test_normalize_contact_email_accepts_blank_or_valid(raw: str | None, expected: str) -> None:
    assert normalize_contact_email(raw) == expected


@pytest.mark.parametrize(
    "bad",
    [
        "not-an-email",
        "@bad-domain.invalid",
        "alice@",
        "alice@localhost",
        "alice@example..org",
        "alice bob@example.org",
        "alice@example.org\r\nX-Hdr: 1",
        f"{'a' * 245}@example.org",
    ],
)
def test_normalize_contact_email_rejects_malformed_without_echo(bad: str) -> None:
    with pytest.raises(ValueError, match="valid email address") as exc_info:
        normalize_contact_email(bad)
    assert bad not in str(exc_info.value)


def test_ephemeral_contact_email_masks_secret_and_normalizes() -> None:
    assert _EmailHolder().contact_email is None
    assert _EmailHolder.model_validate({"contact_email": "   "}).contact_email is None
    holder = _EmailHolder.model_validate({"contact_email": "  alice@example.org "})
    assert holder.contact_email is not None
    assert holder.contact_email.get_secret_value() == "alice@example.org"
    assert "alice@example.org" not in repr(holder)
    assert "alice@example.org" not in holder.model_dump_json()
    with pytest.raises(ValidationError):
        _EmailHolder.model_validate({"contact_email": "bad-email"})


def test_redact_contact_email_masks_raw_and_encoded_forms(tmp_path: Path) -> None:
    logger = open_run_logger(tmp_path, "cli", FakeClock(), ())
    try:
        redact_contact_email(logger, "alice+tag@example.org")
        raw_msg = "failed https://api.example.org?mailto=alice+tag@example.org"
        enc_msg = "failed https://api.example.org?mailto=alice%2Btag%40example.org"
        assert "alice+tag@example.org" not in logger.redact_text(raw_msg)
        assert "alice%2Btag%40example.org" not in logger.redact_text(enc_msg)
        logger.event("M02", "INFO", "probe", {"raw": raw_msg, "enc": enc_msg})
    finally:
        logger.close()
    text = logger.log_file.read_text(encoding="utf-8")
    assert "alice+tag@example.org" not in text
    assert "alice%2Btag%40example.org" not in text
    record = json.loads(text.splitlines()[0])
    assert "***" in record["payload"]["raw"]
    assert "***" in record["payload"]["enc"]
