import re
from types import MappingProxyType

FIELD_PREFIX: str = "all:"
DEFAULT_OPERATOR: str = "AND"
MAX_QUERY_CLAUSES: int = 5
OPERATOR_BY_TOKEN: MappingProxyType[str, str] = MappingProxyType(
    {"AND": "AND", "OR": "OR", "NOT": "ANDNOT", "ANDNOT": "ANDNOT"}
)
TOKEN_PATTERN: re.Pattern[str] = re.compile(r'"[^"]*"|[^\s"]+')
WORD_PATTERN: re.Pattern[str] = re.compile(r"\w+(?:[.'\u2019]\w+)*")
STOPWORD_PATTERN: re.Pattern[str] = re.compile(
    r"an?|and|are|as|at|by|for|from|in|into|is|of|on|or|the|to|with", re.IGNORECASE
)


def _field_clause(token: str) -> str | None:
    words = WORD_PATTERN.findall(token)
    if not words:
        return None
    phrase = " ".join(words)
    return f'{FIELD_PREFIX}"{phrase}"' if len(words) > 1 else f"{FIELD_PREFIX}{phrase}"


def _joined_clauses(tokens: list[str]) -> str:
    expression = ""
    operator = DEFAULT_OPERATOR
    clause_count = 0
    for token in tokens:
        if token in OPERATOR_BY_TOKEN:
            operator = OPERATOR_BY_TOKEN[token]
            continue
        clause = _field_clause(token)
        if clause is None:
            continue
        expression = f"{expression} {operator} {clause}" if expression else clause
        operator = DEFAULT_OPERATOR
        clause_count += 1
        if clause_count == MAX_QUERY_CLAUSES:
            break
    return expression


def arxiv_search_query(term: str) -> str:
    tokens = TOKEN_PATTERN.findall(term)
    content = [
        token
        for token in tokens
        if token in OPERATOR_BY_TOKEN or STOPWORD_PATTERN.fullmatch(token) is None
    ]
    return _joined_clauses(content) or _joined_clauses(tokens)
