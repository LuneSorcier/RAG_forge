import argparse
import hashlib
import re
from pathlib import Path

from m02_runtime.contracts import CanonicalSourceId
from m11_staging_guard.contracts import AcquisitionTarget
from m12_extended_access.contracts import TelegramApiError
from m12_extended_access.telegram.ranking import normalize_isbn13

DOI_QUERY_PATTERN: re.Pattern[str] = re.compile(
    r"^(?:doi:\s*)?(10\.[0-9]{4,9}/[^\s]+)$", re.IGNORECASE
)
ISBN_PREFIX_PATTERN: re.Pattern[str] = re.compile(r"^isbn(?:[- ]?(?:10|13))?[:\s]*", re.IGNORECASE)
ISBN_CHARS_PATTERN: re.Pattern[str] = re.compile(r"^[0-9Xx\-\s]+$")


def format_api_error(error: TelegramApiError) -> str:
    if error.field_errors:
        return "; ".join(f"{field}: {msg}" for field, msg in error.field_errors)
    return error.message


def build_cli_target(query: str) -> AcquisitionTarget:
    cleaned = " ".join(query.strip().split())
    if not cleaned:
        msg = "Query must not be blank"
        raise ValueError(msg)
    doi_match = DOI_QUERY_PATTERN.fullmatch(cleaned)
    if doi_match is not None:
        doi = doi_match.group(1)
        return AcquisitionTarget(
            canonical_id=CanonicalSourceId(f"doi:{doi.lower()}"),
            source_kind="academic_paper",
            title=doi,
            doi=doi,
        )
    isbn_body = ISBN_PREFIX_PATTERN.sub("", cleaned).strip()
    if ISBN_CHARS_PATTERN.fullmatch(isbn_body) is not None:
        isbn13 = normalize_isbn13(isbn_body)
        if isbn13 is not None:
            return AcquisitionTarget(
                canonical_id=CanonicalSourceId(f"isbn:{isbn13}"),
                source_kind="book",
                title=isbn13,
                isbn=isbn13,
            )
    digest = hashlib.sha256(cleaned.lower().encode("utf-8")).hexdigest()[:12]
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId(f"tg-cli:{digest}"),
        source_kind="academic_paper",
        title=cleaned,
    )


def build_telegram_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rag-forge-tg",
        description="Headless CLI for RAG Forge Telegram fallback",
    )
    parser.add_argument("--root", type=Path, default=None, help="Repository root path")
    sub = parser.add_subparsers(dest="command", required=True)

    login = sub.add_parser("login", help="Sign in to Telegram and store encrypted session")
    login.add_argument("--root", type=Path, default=argparse.SUPPRESS)
    login.add_argument("--api-id", type=str, default=None)
    login.add_argument("--phone", type=str, default=None)
    login.add_argument("--handle", type=str, default=None)
    login.add_argument("--fallback", action="append", default=[])
    login.add_argument("--kind", choices=("bot", "group"), default="bot")
    login.add_argument("--disabled", action="store_true", default=False)

    whoami = sub.add_parser("whoami", help="Validate saved Telegram session")
    whoami.add_argument("--root", type=Path, default=argparse.SUPPRESS)

    test_cmd = sub.add_parser("test", help="Test connectivity to primary Telegram target")
    test_cmd.add_argument("--root", type=Path, default=argparse.SUPPRESS)
    test_cmd.add_argument("--handle", type=str, default=None)
    test_cmd.add_argument("--kind", choices=("bot", "group"), default="bot")

    send = sub.add_parser("send", help="Fetch a document by DOI, ISBN, or title")
    send.add_argument("query", type=str, help="DOI, ISBN, or document title")
    send.add_argument("--root", type=Path, default=argparse.SUPPRESS)
    return parser
