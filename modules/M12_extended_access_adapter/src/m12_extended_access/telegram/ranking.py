import re
from dataclasses import dataclass
from types import MappingProxyType

from m11_staging_guard.contracts import AcquisitionTarget
from m12_extended_access.contracts import SupportedIdentifier
from m12_extended_access.telegram.protocol import TelegramButtonProtocol, TelegramMessageProtocol

FORMAT_SCORES: MappingProxyType[str, int] = MappingProxyType(
    {"pdf": 400, "epub": 300, "djvu": 200, "mobi": 100}
)
SIZE_MULTIPLIERS: MappingProxyType[str, float] = MappingProxyType(
    {"b": 1.0, "kb": 1024.0, "mb": 1048576.0, "gb": 1073741824.0}
)
PREFERRED_MIN_BYTES: int = 102400
PREFERRED_MAX_BYTES: int = 83886080
MIN_VALID_BYTES: int = 8192
MAX_VALID_BYTES: int = 209715200
SIZE_BONUS: int = 80
BAD_SIZE_PENALTY: int = 150
OLDER_YEAR_PENALTY: int = 250
ISBN10_LEN: int = 10
ISBN13_LEN: int = 13
MAX_TRANSIENT_STATUS_CHARS: int = 120

DOI_PREFIX_PATTERN: re.Pattern[str] = re.compile(r"^doi:\s*", re.IGNORECASE)
NON_ALNUM_ISBN_PATTERN: re.Pattern[str] = re.compile(r"[^0-9Xx]")
FORMAT_PATTERN: re.Pattern[str] = re.compile(r"\b(pdf|epub|djvu|mobi)\b", re.IGNORECASE)
SIZE_PATTERN: re.Pattern[str] = re.compile(
    r"\b([0-9]+(?:\.[0-9]+)?)\s*(gb|mb|kb|b)\b", re.IGNORECASE
)
YEAR_PATTERN: re.Pattern[str] = re.compile(r"\b(19[0-9]{2}|20[0-9]{2})\b")
DOI_INLINE_PATTERN: re.Pattern[str] = re.compile(r"10\.[0-9]{4,9}/\S+")
ISBN_INLINE_PATTERN: re.Pattern[str] = re.compile(r"\b(?:97[89][-\s]?[0-9-\s]{10,16})\b")
NUMBERED_LINE_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*(?:[#\[(/]?)([1-9][0-9]?)[.)\]\-\s]+(.+)$"
)
CAPTCHA_MARKERS: tuple[str, ...] = (
    "captcha",
    "verification",
    "verify you",
    "human check",
    "not a robot",
    "prove you are human",
    "solve the",
    "bot check",
)
NOT_FOUND_MARKERS: tuple[str, ...] = (
    "not found",
    "no results",
    "nothing found",
    "no matches",
    "0 results",
    "could not find",
    "nao encontrado",
    "não encontrado",
)
TRANSIENT_MARKERS: tuple[str, ...] = (
    "searching",
    "please wait",
    "loading",
    "uploading",
    "fetching",
    "processing",
)
NAV_BUTTON_LABELS: frozenset[str] = frozenset(
    {
        "next",
        "prev",
        "previous",
        "back",
        "cancel",
        "close",
        "menu",
        "help",
        "settings",
        "donate",
        "support",
        "<",
        ">",
        "<<",
        ">>",
    }
)


@dataclass(frozen=True)
class QueryCandidate:
    kind: SupportedIdentifier
    cache_key: str
    query_text: str


@dataclass(frozen=True)
class NumberedOption:
    choice: str
    label: str
    score: int


def normalize_doi(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = DOI_PREFIX_PATTERN.sub("", raw.strip()).strip()
    return cleaned if cleaned else None


def _isbn10_to_isbn13(core_nine: str) -> str:
    prefix = f"978{core_nine}"
    total = sum(int(digit) * (1 if idx % 2 == 0 else 3) for idx, digit in enumerate(prefix))
    check = (10 - (total % 10)) % 10
    return f"{prefix}{check}"


def normalize_isbn13(raw: str | None) -> str | None:
    if raw is None:
        return None
    compact = NON_ALNUM_ISBN_PATTERN.sub("", raw).upper()
    if len(compact) == ISBN13_LEN and compact.isdigit():
        return compact
    if (
        len(compact) == ISBN10_LEN
        and compact[:9].isdigit()
        and (compact[9].isdigit() or compact[9] == "X")
    ):
        return _isbn10_to_isbn13(compact[:9])
    return None


def _first_author(target: AcquisitionTarget) -> str:
    for author in target.authors:
        cleaned = " ".join(author.split())
        if cleaned:
            return cleaned
    return ""


def _title_query_candidate(target: AcquisitionTarget) -> QueryCandidate | None:
    title = " ".join(target.title.split())
    if not title:
        return None
    author = _first_author(target)
    query_text = f"{title} {author}" if author else title
    year_part = str(target.publication_year) if target.publication_year is not None else ""
    cache_key = f"title:{title.lower()}|{author.lower()}|{year_part}"
    return QueryCandidate(kind="title", cache_key=cache_key, query_text=query_text)


def _candidate_for_kind(
    target: AcquisitionTarget,
    kind: SupportedIdentifier,
) -> QueryCandidate | None:
    if kind == "doi":
        doi = normalize_doi(target.doi)
        return QueryCandidate("doi", f"doi:{doi.lower()}", doi) if doi is not None else None
    if kind == "isbn":
        isbn = normalize_isbn13(target.isbn)
        return QueryCandidate("isbn", f"isbn:{isbn}", isbn) if isbn is not None else None
    return _title_query_candidate(target)


def build_query_candidates(
    target: AcquisitionTarget,
    supported: tuple[SupportedIdentifier, ...],
) -> tuple[QueryCandidate, ...]:
    candidates: list[QueryCandidate] = []
    seen_keys: set[str] = set()
    seen_texts: set[str] = set()
    for kind in supported:
        candidate = _candidate_for_kind(target, kind)
        if candidate is None:
            continue
        text_key = candidate.query_text.lower()
        if candidate.cache_key not in seen_keys and text_key not in seen_texts:
            seen_keys.add(candidate.cache_key)
            seen_texts.add(text_key)
            candidates.append(candidate)
    return tuple(candidates)


def is_captcha_text(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in CAPTCHA_MARKERS)


def is_not_found_text(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in NOT_FOUND_MARKERS)


def is_transient_status_text(text: str) -> bool:
    cleaned = " ".join(text.lower().split())
    if not cleaned or len(cleaned) > MAX_TRANSIENT_STATUS_CHARS:
        return False
    return any(marker in cleaned for marker in TRANSIENT_MARKERS)


def _format_score(label: str) -> int:
    best = 0
    for match in FORMAT_PATTERN.finditer(label):
        best = max(best, FORMAT_SCORES.get(match.group(1).lower(), 0))
    return best


def _size_score(label: str) -> int:
    match = SIZE_PATTERN.search(label)
    if match is None:
        return 0
    num = float(match.group(1))
    unit = match.group(2).lower()
    size_bytes = int(num * SIZE_MULTIPLIERS[unit])
    if size_bytes < MIN_VALID_BYTES or size_bytes > MAX_VALID_BYTES:
        return -BAD_SIZE_PENALTY
    if PREFERRED_MIN_BYTES <= size_bytes <= PREFERRED_MAX_BYTES:
        return SIZE_BONUS
    return 0


def _year_penalty(label: str, publication_year: int | None) -> int:
    if publication_year is None:
        return 0
    scrubbed = ISBN_INLINE_PATTERN.sub(" ", DOI_INLINE_PATTERN.sub(" ", label))
    years = [int(match.group(1)) for match in YEAR_PATTERN.finditer(scrubbed)]
    if not years:
        return 0
    return -OLDER_YEAR_PENALTY if max(years) < publication_year else 0


def score_candidate_label(label: str, publication_year: int | None) -> int:
    return _format_score(label) + _size_score(label) + _year_penalty(label, publication_year)


def parse_numbered_options(
    text: str,
    publication_year: int | None,
) -> tuple[NumberedOption, ...]:
    options: list[NumberedOption] = []
    for raw_line in text.splitlines():
        match = NUMBERED_LINE_PATTERN.match(raw_line)
        if match is None:
            continue
        choice = match.group(1)
        label = match.group(2).strip()
        if not label:
            continue
        score = score_candidate_label(label, publication_year)
        options.append(NumberedOption(choice=choice, label=label, score=score))
    indexed = sorted(enumerate(options), key=lambda pair: (-pair[1].score, pair[0]))
    return tuple(item for _, item in indexed)


def _is_nav_button(label: str) -> bool:
    cleaned = " ".join(label.lower().split())
    if not cleaned:
        return True
    if cleaned in NAV_BUTTON_LABELS:
        return True
    return any(word in cleaned for word in ("next page", "prev page", "cancel", "close"))


def select_best_inline_button(
    message: TelegramMessageProtocol,
    publication_year: int | None,
) -> TelegramButtonProtocol | None:
    ranked: list[tuple[int, int, TelegramButtonProtocol]] = []
    idx = 0
    for row in message.buttons:
        for button in row:
            if button.url is not None or _is_nav_button(button.text):
                continue
            score = score_candidate_label(button.text, publication_year)
            ranked.append((-score, idx, button))
            idx += 1
    if not ranked:
        return None
    ranked.sort(key=lambda item: (item[0], item[1]))
    return ranked[0][2]
