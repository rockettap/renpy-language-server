"""Physical-line scanner for Ren'Py source.

Ren'Py scripts are indentation based, but a *logical* line can span several
physical lines (open brackets, backslash continuation, multi-line strings).
The formatter must never touch the inside of those, so this module tracks the
lexical state across lines and reports, for every physical line, whether it
starts a new logical line.

It is deliberately not a parser: it only knows about strings, comments and
brackets, which is enough for whitespace-only formatting.  It also provides a
conservative source-wide check for lexical errors (unterminated strings,
unbalanced brackets and dangling continuations) used by syntax diagnostics.

Assumption: a string opened with a single quote that is still open at the end
of a line continues on the next line (Ren'Py allows this); its content is left
untouched.
"""

from dataclasses import dataclass
from typing import Literal

_OPEN = "([{"
_CLOSE = ")]}"
_STRING_TOKEN = '"'  # stands in for "a complete string literal was seen"

ScanIssueKind = Literal[
    "unterminated-string",
    "unclosed-bracket",
    "mismatched-bracket",
    "dangling-continuation",
]

_EventKind = Literal[
    "quote-open",
    "quote-close",
    "bracket-open",
    "bracket-close",
]
_Event = tuple[_EventKind, int, str]


@dataclass(frozen=True)
class State:
    """Lexical state at a line boundary."""

    quote: str | None = None  # '"', "'", '\"\"\"' or "'''" while inside a string
    depth: int = 0  # open brackets
    backslash: bool = False  # previous line ended with a continuation backslash

    @property
    def clean(self) -> bool:
        """True when the next physical line starts a logical line."""
        return self.quote is None and self.depth == 0 and not self.backslash


@dataclass(frozen=True)
class LineInfo:
    start: State  # state before the line
    end: State  # state after the line
    last_char: str  # last significant char outside strings/comments ('' if none)


@dataclass(frozen=True)
class ScanIssue:
    """A lexical error found while scanning one source file."""

    line: int
    character: int
    end_character: int
    message: str
    kind: ScanIssueKind


def scan_line(line: str, state: State) -> LineInfo:
    return _scan(line, state)


def scan_source(source: str) -> list[ScanIssue]:
    """Return conservative lexical errors for ``source``.

    Only unambiguous problems are reported: a string, bracket or line
    continuation that is still open at the end of the file.  A mismatched
    closing bracket is reported at the closer and the stack is resynchronised
    so one typo does not produce a cascade of errors.
    """
    raw_lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    state = State()
    issues: list[ScanIssue] = []
    brackets: list[tuple[str, int, int]] = []
    open_quote: tuple[str, int, int] | None = None
    last_nonblank: tuple[int, LineInfo, str] | None = None

    for line_number, raw in enumerate(raw_lines):
        events: list[_Event] = []
        info = _scan(raw, state, events)
        if raw.strip():
            last_nonblank = (line_number, info, raw)

        for kind, index, token in events:
            if kind == "quote-open":
                open_quote = (token, line_number, index)
            elif kind == "quote-close":
                open_quote = None
            elif kind == "bracket-open":
                brackets.append((token, line_number, index))
            elif brackets:
                opener, opener_line, _ = brackets[-1]
                if _matches(opener, token):
                    brackets.pop()
                else:
                    issues.append(
                        ScanIssue(
                            line=line_number,
                            character=index,
                            end_character=index + 1,
                            message=(
                                f"Closing '{token}' does not match the open "
                                f"'{opener}' from line {opener_line + 1}."
                            ),
                            kind="mismatched-bracket",
                        )
                    )
                    # Resynchronise at the mismatched closer.
                    brackets.pop()
            else:
                issues.append(
                    ScanIssue(
                        line=line_number,
                        character=index,
                        end_character=index + 1,
                        message=f"Unmatched closing bracket '{token}'.",
                        kind="mismatched-bracket",
                    )
                )

        state = info.end

    if open_quote is not None:
        quote, line_number, index = open_quote
        raw = raw_lines[line_number] if line_number < len(raw_lines) else ""
        issues.append(
            ScanIssue(
                line=line_number,
                character=index,
                end_character=min(index + len(quote), len(raw)),
                message=f"Unterminated string literal (no closing {quote!r}).",
                kind="unterminated-string",
            )
        )

    for opener, line_number, index in brackets:
        issues.append(
            ScanIssue(
                line=line_number,
                character=index,
                end_character=index + 1,
                message=f"Unclosed bracket '{opener}'.",
                kind="unclosed-bracket",
            )
        )

    if last_nonblank is not None:
        line_number, info, raw = last_nonblank
        if info.end.backslash:
            index = raw.rstrip().rfind("\\")
            if index >= 0:
                issues.append(
                    ScanIssue(
                        line=line_number,
                        character=index,
                        end_character=index + 1,
                        message=(
                            "Line continuation character '\\' at the end of the file."
                        ),
                        kind="dangling-continuation",
                    )
                )

    issues.sort(key=lambda issue: (issue.line, issue.character, issue.kind))
    return issues


def _scan(line: str, state: State, events: list[_Event] | None = None) -> LineInfo:
    quote = state.quote
    depth = state.depth
    last = ""
    in_comment = False
    i = 0
    n = len(line)

    while i < n:
        ch = line[i]
        if quote is not None:
            if ch == "\\":
                i += 2  # skip the escaped character
            elif line.startswith(quote, i):
                if events is not None:
                    events.append(("quote-close", i, quote))
                i += len(quote)
                quote = None
                last = _STRING_TOKEN
            else:
                i += 1
            continue

        if ch == "#":
            in_comment = True
            break  # the rest of the line is a comment
        if ch in "\"'":
            quote = ch * 3 if line.startswith(ch * 3, i) else ch
            if events is not None:
                events.append(("quote-open", i, quote))
            i += len(quote)
            continue
        if ch in _OPEN:
            depth += 1
            if events is not None:
                events.append(("bracket-open", i, ch))
        elif ch in _CLOSE:
            depth = max(0, depth - 1)
            if events is not None:
                events.append(("bracket-close", i, ch))
        if not ch.isspace():
            last = ch
        i += 1

    backslash = quote is None and not in_comment and line.rstrip().endswith("\\")
    return LineInfo(
        start=state,
        end=State(quote=quote, depth=depth, backslash=backslash),
        last_char=last,
    )


def _matches(opener: str, closer: str) -> bool:
    return _OPEN.index(opener) == _CLOSE.index(closer)
