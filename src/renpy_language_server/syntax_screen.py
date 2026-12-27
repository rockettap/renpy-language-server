"""Screen-language checks for the opt-in ``syntax_screen`` rule.

Element names come from the bundled completion data.  Property values and
expressions are deliberately left alone, and unknown names are only reported
when they open a block so user-defined extensions and properties stay quiet.
"""

import re
from collections.abc import Sequence
from functools import cache

from .analysis import Analysis, LogicalLine
from .completion_data import data as completion_data
from .index import mask_code
from .syntax import (
    IssueKind,
    SyntaxIssue,
    body_lines,
    finalize_issues,
    is_python_header,
    leading_width,
    logical_text,
    make_issue,
    normalized_lines,
)

_IDENTIFIER = re.compile(r"[A-Za-z_]\w*\Z")
_SCREEN_REQUIRES_COLON = frozenset(
    {"if", "elif", "else", "for", "showif", "python", "transform"}
)


@cache
def _elements() -> frozenset[str]:
    return frozenset(completion_data().screen_elements)


@cache
def _properties() -> frozenset[str]:
    return frozenset(
        name
        for values in completion_data().screen_properties.values()
        for name in values
    )


def screen_issues(
    source: str,
    analysis: Analysis,
    *,
    skip_lines: frozenset[int] | set[int] = frozenset(),
) -> list[SyntaxIssue]:
    """Return screen-language issues for one document."""
    raw_lines = normalized_lines(source)
    screen_lines = _screen_lines(analysis)
    python_lines = body_lines(analysis, lambda line: is_python_header(line.text))
    atl_lines = body_lines(
        analysis, lambda line: line.first_word == "transform" and line.opens_block
    )
    excluded = python_lines | atl_lines

    issues: list[SyntaxIssue] = []
    for line in analysis.lines:
        if line.kind != "code" or line.start_line not in screen_lines:
            continue
        if line.start_line in excluded or line.start_line in skip_lines:
            continue
        raw = raw_lines[line.start_line]
        issues.extend(
            _line_issues(
                line,
                raw_lines,
                leading_width(raw),
                logical_text(raw_lines, line),
            )
        )

    return finalize_issues(issues)


def _screen_lines(analysis: Analysis) -> set[int]:
    result: set[int] = set()
    for block in analysis.blocks:
        if block.line.first_word == "screen":
            result.update(range(block.line.start_line + 1, block.end_line + 1))
    return result


def _line_issues(
    line: LogicalLine, raw_lines: Sequence[str], start: int, text: str
) -> list[SyntaxIssue]:
    word = line.first_word.rstrip(":")

    if word in _SCREEN_REQUIRES_COLON and not mask_code(text).rstrip().endswith(":"):
        return [
            make_issue(
                line.start_line,
                raw_lines,
                start,
                len(raw_lines[line.start_line].rstrip()),
                f"Expected ':' at the end of the screen {word} statement.",
                "missing-screen-colon",
            )
        ]

    if word in {"if", "elif"}:
        return _condition_issue(line, raw_lines, start, text, word)
    if word == "for":
        return _for_issue(line, raw_lines, start, text)
    if word == "use":
        return _use_issue(line, raw_lines, start, text)
    if word == "on":
        rest = text[len("on") :].strip()
        if rest.endswith(":"):
            rest = rest[:-1].rstrip()
        if not rest:
            return [
                _keyword_issue(
                    line,
                    raw_lines,
                    start,
                    "The screen on statement needs an event.",
                    "invalid-screen-statement",
                )
            ]

    if word in _elements() or word in _properties():
        return []
    if line.opens_block:
        return [
            _keyword_issue(
                line,
                raw_lines,
                start,
                f"Unknown screen element '{word}'.",
                "invalid-screen-element",
            )
        ]
    return []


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
        _keyword_issue(
            line,
            raw_lines,
            start,
            f"The screen {word} statement needs a condition.",
            "invalid-screen-statement",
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
    match = re.search(r"\bin\b", mask_code(rest))
    valid = (
        match is not None
        and bool(rest[: match.start()].strip())
        and bool(rest[match.end() :].strip())
    )
    if valid:
        return []
    return [
        _keyword_issue(
            line,
            raw_lines,
            start,
            "Expected a target and an expression around 'in' in the screen for statement.",
            "invalid-screen-statement",
        )
    ]


def _use_issue(
    line: LogicalLine,
    raw_lines: Sequence[str],
    start: int,
    text: str,
) -> list[SyntaxIssue]:
    rest = text[len("use") :].strip()
    if not rest:
        return [
            _keyword_issue(
                line,
                raw_lines,
                start,
                "The screen use statement needs a screen name.",
                "invalid-screen-use",
            )
        ]

    name = rest.split(None, 1)[0].split("(", 1)[0]
    if name == "expression" or _IDENTIFIER.fullmatch(name):
        return []
    return [
        _keyword_issue(
            line,
            raw_lines,
            start,
            f"'{name}' is not a valid screen name.",
            "invalid-screen-use",
        )
    ]


def _keyword_issue(
    line: LogicalLine,
    raw_lines: Sequence[str],
    start: int,
    message: str,
    kind: IssueKind,
) -> SyntaxIssue:
    return make_issue(
        line.start_line,
        raw_lines,
        start,
        max(start + 1, len(raw_lines[line.start_line].rstrip())),
        message,
        kind,
    )
