from dataclasses import dataclass

REGEX_PRECEDING_CHARS: frozenset[str] = frozenset("(=,:;[!&|?{}~+-*%^<>")


@dataclass
class _LexerCursor:
    source: str
    index: int = 0
    line: int = 1
    column: int = 1
    regex_allowed: bool = True

    def current(self) -> str:
        return self.source[self.index]

    def peek(self) -> str:
        next_index = self.index + 1
        return self.source[next_index] if next_index < len(self.source) else ""

    def advance(self) -> str:
        char = self.source[self.index]
        self.index += 1
        if char == "\n":
            self.line += 1
            self.column = 1
        else:
            self.column += 1
        return char


def _consume_quoted(cursor: _LexerCursor, quote: str) -> None:
    cursor.advance()
    while cursor.index < len(cursor.source):
        char = cursor.advance()
        if char == "\\" and cursor.index < len(cursor.source):
            cursor.advance()
        elif char == quote:
            return


def _consume_regex(cursor: _LexerCursor) -> None:
    cursor.advance()
    in_class = False
    while cursor.index < len(cursor.source):
        char = cursor.advance()
        if char == "\\" and cursor.index < len(cursor.source):
            cursor.advance()
        elif char == "[":
            in_class = True
        elif char == "]":
            in_class = False
        elif (char == "/" and not in_class) or char == "\n":
            return


def _consume_line_comment(cursor: _LexerCursor) -> None:
    while cursor.index < len(cursor.source) and cursor.current() != "\n":
        cursor.advance()


def _consume_block_comment(cursor: _LexerCursor) -> None:
    cursor.advance()
    cursor.advance()
    while cursor.index < len(cursor.source):
        if cursor.current() == "*" and cursor.peek() == "/":
            cursor.advance()
            cursor.advance()
            return
        cursor.advance()


def _handle_slash(cursor: _LexerCursor) -> tuple[int, int, str] | None:
    start_line = cursor.line
    start_col = cursor.column
    next_char = cursor.peek()
    if next_char == "/":
        _consume_line_comment(cursor)
        return (start_line, start_col, "line comment in JavaScript")
    if next_char == "*":
        _consume_block_comment(cursor)
        return (start_line, start_col, "block comment in JavaScript")
    if cursor.regex_allowed:
        _consume_regex(cursor)
        cursor.regex_allowed = False
        return None
    cursor.advance()
    cursor.regex_allowed = True
    return None


def find_js_comments(source: str) -> tuple[tuple[int, int, str], ...]:
    cursor = _LexerCursor(source=source)
    hits: list[tuple[int, int, str]] = []
    while cursor.index < len(source):
        char = cursor.current()
        if char in {"'", '"', "`"}:
            _consume_quoted(cursor, char)
            cursor.regex_allowed = False
        elif char == "/":
            hit = _handle_slash(cursor)
            if hit is not None:
                hits.append(hit)
        else:
            cursor.advance()
            if not char.isspace():
                cursor.regex_allowed = char in REGEX_PRECEDING_CHARS
    return tuple(hits)
