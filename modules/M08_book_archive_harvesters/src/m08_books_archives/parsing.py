import html
import re
from collections.abc import Sequence

from m02_runtime.contracts import JsonValue, LogValue
from m06_harvest_core.contracts import DiscoveredCandidate, ProviderResponseInvalid

TAG_PATTERN: re.Pattern[str] = re.compile(r"<[^>]+>")
WHITESPACE_PATTERN: re.Pattern[str] = re.compile(r"\s+")
YEAR_PATTERN: re.Pattern[str] = re.compile(r"\b(1[5-9]\d{2}|20\d{2}|2100)\b")
ISBN_STRIP_PATTERN: re.Pattern[str] = re.compile(r"[\s-]")
ISBN13_PATTERN: re.Pattern[str] = re.compile(r"^97[89]\d{10}$")
ISBN10_PATTERN: re.Pattern[str] = re.compile(r"^\d{9}[\dX]$")
ISBN13_LENGTH: int = 13
MIN_VALID_YEAR: int = 1500
MAX_VALID_YEAR: int = 2100
MAX_QUERY_TOKENS: int = 5
MAX_QUERY_LENGTH: int = 120
QUERY_BRACKETS_PATTERN: re.Pattern[str] = re.compile(r"[()\[\]{}]")
QUERY_TOKEN_PATTERN: re.Pattern[str] = re.compile(r'[^\s"]*"[^"]*"|[^\s"]+')
TRAILING_UNQUOTED_TOKEN_PATTERN: re.Pattern[str] = re.compile(r'[^\s"]+$')
QUERY_EDGE_PUNCTUATION: str = ",;:?!'"
BINARY_BOOLEAN_OPERATORS: frozenset[str] = frozenset({"AND", "OR"})
UNARY_BOOLEAN_OPERATORS: frozenset[str] = frozenset({"NOT"})
BOOLEAN_OPERATORS: frozenset[str] = frozenset({"AND", "OR", "NOT"})
QUERY_FILLER_WORDS: frozenset[str] = frozenset(
    {
        "a",
        "about",
        "an",
        "and",
        "at",
        "by",
        "for",
        "from",
        "in",
        "into",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
    }
)


def clean_plain_text(raw_text: str | None) -> str:
    if not raw_text:
        return ""
    stripped = TAG_PATTERN.sub(" ", raw_text)
    unescaped = html.unescape(stripped)
    return WHITESPACE_PATTERN.sub(" ", unescaped).strip()


def extract_year(raw_value: JsonValue) -> int | None:
    if isinstance(raw_value, bool):
        return None
    if isinstance(raw_value, int):
        return raw_value if MIN_VALID_YEAR <= raw_value <= MAX_VALID_YEAR else None
    if isinstance(raw_value, str):
        match = YEAR_PATTERN.search(raw_value)
        if match is not None:
            return int(match.group(1))
    return None


def normalize_isbn(raw_isbn: str) -> str | None:
    cleaned = ISBN_STRIP_PATTERN.sub("", raw_isbn).upper()
    if ISBN13_PATTERN.match(cleaned) or ISBN10_PATTERN.match(cleaned):
        return cleaned
    return None


def preferred_isbn(raw_values: Sequence[str]) -> str | None:
    valid = [item for item in (normalize_isbn(raw) for raw in raw_values) if item is not None]
    thirteen = [item for item in valid if len(item) == ISBN13_LENGTH]
    if thirteen:
        return thirteen[0]
    return valid[0] if valid else None


def require_json_object(payload: JsonValue, source_name: str) -> dict[str, JsonValue]:
    if not isinstance(payload, dict):
        message = f"{source_name} returned a non-object JSON payload"
        raise ProviderResponseInvalid(message)
    return payload


def require_json_object_field(
    payload: dict[str, JsonValue], source_name: str, field_name: str
) -> dict[str, JsonValue]:
    value = payload.get(field_name)
    if not isinstance(value, dict):
        message = f"{source_name} payload field '{field_name}' is not an object"
        raise ProviderResponseInvalid(message)
    return value


def require_json_list(value: JsonValue, source_name: str, field_name: str) -> list[JsonValue]:
    if not isinstance(value, list):
        message = f"{source_name} payload field '{field_name}' is not a list"
        raise ProviderResponseInvalid(message)
    return value


def string_value(value: JsonValue) -> str | None:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    return None


def mapping_value(value: JsonValue) -> dict[str, JsonValue] | None:
    return value if isinstance(value, dict) else None


def first_string(value: JsonValue) -> str | None:
    values = string_list(value)
    return values[0] if values else None


def first_year(value: JsonValue) -> int | None:
    candidates = value if isinstance(value, list) else [value]
    for entry in candidates:
        year = extract_year(entry)
        if year is not None:
            return year
    return None


def string_list(value: JsonValue) -> tuple[str, ...]:
    if isinstance(value, str):
        single = string_value(value)
        return () if single is None else (single,)
    if not isinstance(value, list):
        return ()
    return tuple(item for item in (string_value(entry) for entry in value) if item is not None)


def search_log_payload(
    provider_name: str, results: Sequence[DiscoveredCandidate]
) -> dict[str, LogValue]:
    return {
        "provider": provider_name,
        "candidate_count": len(results),
        "with_doi_count": sum(1 for item in results if item.doi is not None),
        "with_isbn_count": sum(1 for item in results if item.isbn is not None),
        "with_open_url_count": sum(1 for item in results if item.open_download_urls),
    }


def collect_round_robin(
    buckets: Sequence[Sequence[DiscoveredCandidate]], limit: int
) -> tuple[DiscoveredCandidate, ...]:
    if limit <= 0 or not buckets:
        return ()
    selected: list[DiscoveredCandidate] = []
    max_depth = max((len(bucket) for bucket in buckets), default=0)
    for position in range(max_depth):
        for bucket in buckets:
            if position < len(bucket):
                selected.append(bucket[position])
                if len(selected) >= limit:
                    return tuple(selected)
    return tuple(selected)


def _clean_query_token(raw_token: str) -> str | None:
    if '"' not in raw_token:
        cleaned = raw_token.strip(QUERY_EDGE_PUNCTUATION)
        return cleaned if cleaned else None
    prefix, _, remainder = raw_token.partition('"')
    phrase = remainder[:-1].strip()
    if not phrase.strip(QUERY_EDGE_PUNCTUATION).strip():
        return None
    clean_prefix = prefix.lstrip(QUERY_EDGE_PUNCTUATION)
    return f'{clean_prefix}"{phrase}"'


def _tokenize_search_term(raw_term: str) -> list[str]:
    collapsed = WHITESPACE_PATTERN.sub(" ", QUERY_BRACKETS_PATTERN.sub(" ", raw_term)).strip()
    tokens: list[str] = []
    for raw_token in QUERY_TOKEN_PATTERN.findall(collapsed):
        cleaned = _clean_query_token(raw_token)
        if cleaned is not None:
            tokens.append(cleaned)
    return tokens


def _deduplicate_tokens(tokens: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for token in tokens:
        if token in BOOLEAN_OPERATORS:
            if unique and (
                unique[-1] not in BOOLEAN_OPERATORS
                or (token in UNARY_BOOLEAN_OPERATORS and unique[-1] in BINARY_BOOLEAN_OPERATORS)
            ):
                unique.append(token)
            continue
        folded = token.casefold()
        if folded not in seen:
            seen.add(folded)
            unique.append(token)
    return unique


def _strip_edge_operators(tokens: list[str]) -> list[str]:
    trimmed = list(tokens)
    while trimmed and trimmed[0] in BOOLEAN_OPERATORS:
        trimmed.pop(0)
    while trimmed and trimmed[-1] in BOOLEAN_OPERATORS:
        trimmed.pop()
    return trimmed


def _compact_query_tokens(tokens: Sequence[str]) -> list[str]:
    content = [
        token
        for token in tokens
        if token in BOOLEAN_OPERATORS or token.casefold() not in QUERY_FILLER_WORDS
    ]
    selected = _deduplicate_tokens(content if content else tokens)[:MAX_QUERY_TOKENS]
    cleaned = _strip_edge_operators(selected)
    if cleaned:
        return cleaned
    fallback = [token for token in tokens if token not in BOOLEAN_OPERATORS]
    return _deduplicate_tokens(fallback if fallback else tokens)[:MAX_QUERY_TOKENS]


def _strip_trailing_operator_text(text: str) -> str:
    result = text.rstrip()
    while result:
        head, sep, tail = result.rpartition(" ")
        if tail not in BOOLEAN_OPERATORS:
            return result
        result = head.rstrip() if sep else ""
    return ""


def _close_or_trim_unbalanced_quote(text: str) -> str:
    if text.count('"') % 2 == 0:
        return text
    last_quote = text.rfind('"')
    trimmed = text[: MAX_QUERY_LENGTH - 1].rstrip()
    if last_quote < len(trimmed):
        inner = trimmed[last_quote + 1 :].strip(QUERY_EDGE_PUNCTUATION).strip()
        if inner:
            return f'{trimmed}"'
    prefix = text[:last_quote]
    return _strip_trailing_operator_text(TRAILING_UNQUOTED_TOKEN_PATTERN.sub("", prefix).rstrip())


def _truncate_query_length(text: str) -> str:
    if len(text) <= MAX_QUERY_LENGTH:
        return _close_or_trim_unbalanced_quote(text)
    sliced = text[:MAX_QUERY_LENGTH].rstrip()
    if " " in sliced:
        head = sliced.rsplit(" ", 1)[0].strip()
        if head:
            sliced = head
    balanced = _close_or_trim_unbalanced_quote(sliced)
    if not balanced.endswith('"'):
        balanced = balanced.rstrip(QUERY_EDGE_PUNCTUATION).rstrip()
    return _strip_trailing_operator_text(balanced)


def normalize_search_term(raw_term: str) -> str:
    tokens = _tokenize_search_term(raw_term)
    if not tokens:
        return ""
    chosen = _compact_query_tokens(tokens) if len(tokens) > MAX_QUERY_TOKENS else tokens
    return _truncate_query_length(" ".join(chosen))


def query_normalization_log_payload(
    provider_name: str,
    language: str,
    original_length: int,
    normalized_length: int,
) -> dict[str, LogValue]:
    return {
        "provider": provider_name,
        "language": language,
        "original_length": original_length,
        "normalized_length": normalized_length,
    }
