"""Conservative statement-grammar checks for the opt-in ``syntax_statement``.

The checks only validate the *shape* of well-known Ren'Py statements.  They do
not try to parse expressions or to know custom statements registered through
``renpy.register_statement``.
"""

import re
from collections.abc import Sequence

from .analysis import Analysis, LogicalLine
from .index import mask_code
from .syntax import (
    IssueKind,
    SyntaxIssue,
    body_lines,
    finalize_issues,
    is_python_header,
    leading_width,
    make_issue,
    normalized_lines,
)

_LABEL_NAME = re.compile(r"[A-Za-z_.][\w.]*\Z")
_IDENTIFIER = re.compile(r"[A-Za-z_]\w*\Z")
_DOTTED_NAME = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\Z")
_FOR_IN = re.compile(r"\bin\b")
_DYNAMIC = frozenset({"expression", "screen"})
_DYNAMIC_START = frozenset("\"'$[")

# Blocks whose bodies are not ordinary Ren'Py statements.
_SKIP_ROOTS = frozenset(
    {
        "screen",
        "transform",
        "image",
        "style",
        "layeredimage",
        "testcase",
        "testsuite",
    }
)
_ATL_STATEMENT_ROOTS = frozenset({"show", "scene", "camera"})


def statement_issues(
    source: str,
    analysis: Analysis,
    *,
    skip_lines: frozenset[int] | set[int] = frozenset(),
) -> list[SyntaxIssue]:
    """Return statement-grammar issues for one document."""
    raw_lines = normalized_lines(source)
    skipped = body_lines(analysis, _skips_statements)
    issues: list[SyntaxIssue] = []

    for line in analysis.lines:
        if line.kind != "code" or line.start_line in skipped:
            continue
        if line.start_line in skip_lines:
            continue
        raw = raw_lines[line.start_line]
        issues.extend(_line_issues(line, raw_lines, leading_width(raw), line.text))

    issues.extend(_menu_issues(analysis, raw_lines, skipped, skip_lines))
    return finalize_issues(issues)


def _skips_statements(line: LogicalLine) -> bool:
    word = line.first_word.rstrip(":")
    if word in _SKIP_ROOTS or is_python_header(line.text):
        return True
    if word in _ATL_STATEMENT_ROOTS and line.opens_block:
        return not (word == "show" and _second_word(line.text) == "screen")
    return False


def _second_word(text: str) -> str:
    parts = text.split()
    return parts[1] if len(parts) > 1 else ""


def _line_issues(
    line: LogicalLine, raw_lines: Sequence[str], start: int, text: str
) -> list[SyntaxIssue]:
    word = line.first_word
    if word == "label":
        return _declaration_issue(
            line, raw_lines, start, text, word, _LABEL_NAME, "invalid-label-name"
        )
    if word == "screen":
        return _declaration_issue(
            line, raw_lines, start, text, word, _IDENTIFIER, "invalid-screen-name"
        )
    if word == "transform":
        return _declaration_issue(
            line, raw_lines, start, text, word, _IDENTIFIER, "invalid-transform-name"
        )
    if word in {"if", "elif", "while"}:
        return _condition_issue(line, raw_lines, start, text, word)
    if word == "for":
        return _for_issue(line, raw_lines, start, text)
    if word in {"jump", "call"}:
        return _jump_issue(line, raw_lines, start, text, word)
    return []


def _declaration_issue(
    line: LogicalLine,
    raw_lines: Sequence[str],
    start: int,
    text: str,
    keyword: str,
    pattern: re.Pattern[str],
    kind: IssueKind,
) -> list[SyntaxIssue]:
    token, offset = _name_token(text, keyword)
    if token and pattern.fullmatch(token):
        return []
    message = f"The {keyword} statement needs a valid name."
    return [_token_issue(line, raw_lines, start, offset, token, message, kind)]


def _name_token(text: str, keyword: str) -> tuple[str, int]:
    rest = text[len(keyword) :]
    match = re.search(r"[^\s:(]+", rest)
    if match is None:
        return "", len(text)
    return match.group(0), len(keyword) + match.start()


def _token_issue(
    line: LogicalLine,
    raw_lines: Sequence[str],
    start: int,
    offset: int,
    token: str,
    message: str,
    kind: IssueKind,
) -> SyntaxIssue:
    if token:
        return make_issue(
            line.start_line,
            raw_lines,
            start + offset,
            start + offset + len(token),
            message,
            kind,
        )
    raw = raw_lines[line.start_line]
    return make_issue(
        line.start_line,
        raw_lines,
        start,
        max(start + 1, len(raw.rstrip())),
        message,
        kind,
    )


def _condition_issue(
    line: LogicalLine,
    raw_lines: Sequence[str],
    start: int,
    text: str,
    word: str,
) -> list[SyntaxIssue]:
    rest = text[len(word) :].strip()
    if rest.endswith(":"):
        rest = rest[:-1].rstrip()
    if rest:
        return []
    return [
        _token_issue(
            line,
            raw_lines,
            start,
            0,
            word,
            f"The {word} statement needs a condition.",
            "empty-condition",
        )
    ]


def _for_issue(
    line: LogicalLine,
    raw_lines: Sequence[str],
    start: int,
    text: str,
) -> list[SyntaxIssue]:
    rest = text[len("for") :].strip()
    if rest.endswith(":"):
        rest = rest[:-1].rstrip()

    match = _FOR_IN.search(mask_code(rest))
    valid = (
        match is not None
        and bool(rest[: match.start()].strip())
        and bool(rest[match.end() :].strip())
    )
    if valid:
        return []
    return [
        _token_issue(
            line,
            raw_lines,
            start,
            0,
            line.first_word,
            "Expected a target and an expression around 'in' in the for statement.",
            "invalid-for-statement",
        )
    ]


def _jump_issue(
    line: LogicalLine,
    raw_lines: Sequence[str],
    start: int,
    text: str,
    word: str,
) -> list[SyntaxIssue]:
    rest = text[len(word) :].strip()
    if not rest:
        return [
            _token_issue(
                line,
                raw_lines,
                start,
                0,
                word,
                f"The {word} statement needs a target.",
                "invalid-jump-target",
            )
        ]

    first = rest.split(None, 1)[0]
    if first in _DYNAMIC or first[0] in _DYNAMIC_START:
        return []

    name = first.split("(", 1)[0]
    if name and _LABEL_NAME.fullmatch(name):
        return []

    offset = text.find(first, len(word))
    return [
        _token_issue(
            line,
            raw_lines,
            start,
            offset,
            first,
            f"'{first}' is not a valid label target.",
            "invalid-jump-target",
        )
    ]


def _menu_issues(
    analysis: Analysis,
    raw_lines: Sequence[str],
    skipped: set[int],
    skip_lines: frozenset[int] | set[int],
) -> list[SyntaxIssue]:
    issues: list[SyntaxIssue] = []
    for block in analysis.blocks:
        if block.line.first_word.rstrip(":") != "menu":
            continue
        body = [
            line
            for line in analysis.lines
            if block.line.start_line < line.start_line <= block.end_line
            and line.kind == "code"
        ]
        if not body:
            continue

        body_indent = body[0].indent
        direct = [line for line in body if line.indent == body_indent]
        quoted = [
            line
            for line in direct
            if line.text.startswith(('"', "'"))
            and line.start_line == line.end_line
            and line.start_line not in skipped
            and line.start_line not in skip_lines
        ]
        if not quoted:
            continue

        # The first bare string in a menu body is the optional caption; it does
        # not need a colon.  Everything after it is a choice.
        if not _ends_with_colon(quoted[0].text):
            quoted = quoted[1:]

        for line in quoted:
            if _ends_with_colon(line.text):
                continue
            raw = raw_lines[line.start_line]
            issues.append(
                make_issue(
                    line.start_line,
                    raw_lines,
                    leading_width(raw),
                    len(raw.rstrip()),
                    "Menu choices must end with ':'.",
                    "missing-menu-colon",
                )
            )
    return issues


def _ends_with_colon(text: str) -> bool:
    return mask_code(text).rstrip().endswith(":")
