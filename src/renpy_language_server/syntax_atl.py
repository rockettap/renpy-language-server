"""ATL checks for the opt-in ``syntax_atl`` rule.

ATL bodies are recognised from ``transform``, ``image``, ``scene``, ``camera``
and ``show`` blocks.  Known ATL statements and transform properties come from
the bundled completion data, and custom warpers are read from
``numeric_warpers``.
"""

import re
from collections.abc import Sequence
from functools import cache

from .analysis import Analysis, LogicalLine
from .completion_data import data as completion_data
from .numeric_args import ATL_WARPERS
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

_ATL_ROOTS = frozenset({"transform", "image", "scene", "camera"})
_ATL_BLOCKS = frozenset({"block", "parallel", "choice", "on"})
_ATL_KEYWORDS = frozenset(
    {
        "block",
        "parallel",
        "choice",
        "contains",
        "contain",
        "time",
        "pause",
        "repeat",
        "on",
        "event",
        "function",
        "pass",
    }
)
_ATL_DURATION = frozenset({"time", "linear", "ease", "easein", "easeout"})
_OPTIONAL_DURATION = frozenset({"pause", "instant"})
_NUMBER = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)")


@cache
def _properties() -> frozenset[str]:
    return frozenset(completion_data().atl_properties)


def atl_issues(
    source: str,
    analysis: Analysis,
    warpers: frozenset[str] = ATL_WARPERS,
    *,
    skip_lines: frozenset[int] | set[int] = frozenset(),
) -> list[SyntaxIssue]:
    """Return ATL issues for one document."""
    raw_lines = normalized_lines(source)
    atl_lines = body_lines(analysis, _is_atl_root)
    python_lines = body_lines(analysis, lambda line: is_python_header(line.text))
    duration = _ATL_DURATION | {
        name for name in warpers if name not in _OPTIONAL_DURATION
    }
    known = _ATL_KEYWORDS | _properties() | warpers

    issues: list[SyntaxIssue] = []
    for line in analysis.lines:
        if line.kind != "code" or line.start_line not in atl_lines:
            continue
        if line.start_line in python_lines or line.start_line in skip_lines:
            continue
        raw = raw_lines[line.start_line]
        issues.extend(
            _line_issues(
                line,
                raw_lines,
                leading_width(raw),
                line.text,
                known,
                duration,
            )
        )

    return finalize_issues(issues)


def _is_atl_root(line: LogicalLine) -> bool:
    parts = line.text.split()
    if not parts:
        return False
    word = parts[0].rstrip(":")
    if word in _ATL_ROOTS:
        return True
    if word == "show":
        return len(parts) < 2 or parts[1] != "screen"
    return False


def _line_issues(
    line: LogicalLine,
    raw_lines: Sequence[str],
    start: int,
    text: str,
    known: frozenset[str],
    duration: frozenset[str],
) -> list[SyntaxIssue]:
    word = line.first_word.rstrip(":")

    if word in _ATL_BLOCKS:
        if not line.opens_block:
            return [
                _issue(
                    line,
                    raw_lines,
                    start,
                    f"Expected ':' at the end of the ATL {word} statement.",
                    "missing-atl-colon",
                )
            ]
        if word == "on" and not _events(text):
            return [
                _issue(
                    line,
                    raw_lines,
                    start,
                    "The ATL on statement needs an event name.",
                    "invalid-atl-statement",
                )
            ]
        return []

    if word in duration:
        rest = text[len(word) :].strip()
        if not rest:
            return [
                _issue(
                    line,
                    raw_lines,
                    start,
                    f"The ATL {word} statement needs a duration.",
                    "invalid-atl-duration",
                )
            ]
        return []

    if word.startswith(("u_", "gl_")) or word in known:
        return []

    if line.opens_block:
        return [
            _issue(
                line,
                raw_lines,
                start,
                f"Unknown ATL block '{word}'.",
                "invalid-atl-block",
            )
        ]
    if _looks_like_warper(text):
        return [
            _issue(
                line,
                raw_lines,
                start,
                f"Unknown ATL statement or warper '{word}'.",
                "invalid-atl-statement",
            )
        ]
    return []


def _events(text: str) -> bool:
    rest = text[len("on") :].strip()
    if rest.endswith(":"):
        rest = rest[:-1].rstrip()
    return bool(rest)


def _looks_like_warper(text: str) -> bool:
    parts = text.split()
    return len(parts) >= 3 and _NUMBER.match(parts[1]) is not None


def _issue(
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
