import codecs
import re
from collections.abc import Iterable
from types import MappingProxyType

HEADER_SCAN_BYTES: int = 4096
UTF8_BOM: bytes = b"\xef\xbb\xbf"
CONTENT_TYPE_CHARSET_PATTERN: re.Pattern[str] = re.compile(
    r"(?:^|[;\s\"'])charset\s*=\s*[\"']?([A-Za-z0-9._-]+)",
    re.IGNORECASE,
)
META_TAG_PATTERN: re.Pattern[bytes] = re.compile(rb"<meta\b[^>]{0,512}>", re.IGNORECASE)
HTTP_EQUIV_CONTENT_TYPE_PATTERN: re.Pattern[str] = re.compile(
    r"\bhttp-equiv\s*=\s*[\"']?content-type[\"']?",
    re.IGNORECASE,
)
META_DIRECT_CHARSET_PATTERN: re.Pattern[str] = re.compile(
    r"(?:^<meta\s+|\s)charset\s*=\s*[\"']?([A-Za-z0-9._-]+)",
    re.IGNORECASE,
)
META_CONTENT_ATTR_PATTERN: re.Pattern[str] = re.compile(r"\bcontent\s*=", re.IGNORECASE)
CHARSET_ALIASES: MappingProxyType[str, str] = MappingProxyType(
    {
        "euc-kr": "cp949",
        "euckr": "cp949",
        "ks_c_5601-1987": "cp949",
        "ksc5601": "cp949",
        "ksc_5601": "cp949",
        "korean": "cp949",
        "ms949": "cp949",
        "windows-949": "cp949",
        "shift_jis": "cp932",
        "shift-jis": "cp932",
        "sjis": "cp932",
        "s-jis": "cp932",
        "x-sjis": "cp932",
        "ms932": "cp932",
        "windows-31j": "cp932",
        "gb2312": "gb18030",
        "gbk": "gb18030",
        "gb_2312-80": "gb18030",
        "x-gbk": "gb18030",
        "utf8": "utf-8",
    }
)
DISALLOWED_CHARSETS: frozenset[str] = frozenset(
    {
        "idna",
        "punycode",
        "raw-unicode-escape",
        "raw_unicode_escape",
        "undefined",
        "unicode-escape",
        "unicode_escape",
    }
)
UTF8_NAMES: frozenset[str] = frozenset({"utf-8", "utf-8-sig", "utf_8", "utf_8_sig"})
LANGUAGE_FALLBACK_CHARSETS: MappingProxyType[str, tuple[str, ...]] = MappingProxyType(
    {
        "ko": ("cp949",),
        "ja": ("cp932", "euc-jp"),
        "zh": ("gb18030", "big5"),
    }
)


def _normalize_charset(raw_charset: str | None) -> str | None:
    cleaned = raw_charset.strip().lower() if raw_charset is not None else ""
    mapped = CHARSET_ALIASES.get(cleaned, cleaned)
    if not mapped or mapped in DISALLOWED_CHARSETS:
        return None
    try:
        canonical = codecs.lookup(mapped).name
    except LookupError:
        return None
    return None if canonical in DISALLOWED_CHARSETS else mapped


def _header_charset(declared_content_type: str | None) -> str | None:
    if declared_content_type is None:
        return None
    match = CONTENT_TYPE_CHARSET_PATTERN.search(declared_content_type)
    return _normalize_charset(match.group(1)) if match is not None else None


def _extract_meta_charset(tag_text: str) -> str | None:
    if HTTP_EQUIV_CONTENT_TYPE_PATTERN.search(tag_text) is not None:
        match = CONTENT_TYPE_CHARSET_PATTERN.search(tag_text)
        return _normalize_charset(match.group(1)) if match is not None else None
    if META_CONTENT_ATTR_PATTERN.search(tag_text) is not None:
        return None
    match = META_DIRECT_CHARSET_PATTERN.search(tag_text)
    return _normalize_charset(match.group(1)) if match is not None else None


def _meta_charsets(raw_bytes: bytes) -> tuple[str, ...]:
    head = raw_bytes[:HEADER_SCAN_BYTES]
    found: list[str] = []
    for match in META_TAG_PATTERN.finditer(head):
        tag_text = match.group(0).decode("ascii", errors="ignore")
        charset = _extract_meta_charset(tag_text)
        if charset is not None and charset not in found:
            found.append(charset)
    return tuple(found)


def _language_charsets(language_hint: str | None) -> tuple[str, ...]:
    if language_hint is None:
        return ()
    primary = language_hint.strip().lower().split("-", maxsplit=1)[0]
    return LANGUAGE_FALLBACK_CHARSETS.get(primary, ())


def _append_unique(target: list[str], values: Iterable[str]) -> None:
    for item in values:
        if item not in UTF8_NAMES and item not in target:
            target.append(item)


def _candidate_encodings(
    raw_bytes: bytes,
    declared_content_type: str | None,
    language_hint: str | None,
    *,
    is_html: bool,
) -> tuple[str, ...]:
    ordered: list[str] = []
    header = _header_charset(declared_content_type)
    if header is not None:
        _append_unique(ordered, (header,))
    _append_unique(ordered, _meta_charsets(raw_bytes))
    if is_html:
        _append_unique(ordered, _language_charsets(language_hint))
    return tuple(ordered)


def _can_decode_strict(raw_bytes: bytes, encoding: str) -> bool:
    try:
        raw_bytes.decode(encoding, errors="strict")
    except (UnicodeDecodeError, LookupError):
        return False
    return True


def detect_text_encoding(
    raw_bytes: bytes,
    declared_content_type: str | None,
    language_hint: str | None = None,
    *,
    is_html: bool = False,
) -> str | None:
    if b"\x00" in raw_bytes:
        return None
    utf8_codec = "utf-8-sig" if raw_bytes.startswith(UTF8_BOM) else "utf-8"
    if _can_decode_strict(raw_bytes, utf8_codec):
        return utf8_codec
    candidates = _candidate_encodings(
        raw_bytes, declared_content_type, language_hint, is_html=is_html
    )
    for encoding in candidates:
        if _can_decode_strict(raw_bytes, encoding):
            return encoding
    return None
