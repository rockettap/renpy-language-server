"""Conservative syntax checks for Ren'Py source.

The server does not build a full Ren'Py parse tree.  This module combines the
lexical checks from :mod:`renpy_language_server.scanner` with a small
indentation/block check built on :class:`~renpy_language_server.analysis.Analysis`.
Only errors that are unambiguous are reported; anything that could be valid
Ren'Py syntax is left alone.
"""

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from .analysis import Analysis, LogicalLine
from .index import mask_code
from .scanner import ScanIssue, scan_source

# ``python [early] [hide] [in store]``, optionally prefixed by ``init`` or
# ``translate <language>``.  The order of the optional clauses is not enforced
# here: this helper only decides which lines contain Python, and accepting a
# slightly odd header is safer than parsing its body as Ren'Py statements.
_PYTHON_HEADER = re.compile(
    r"^(?:"
    r"(?:init(?:\s+[-+]?\d+)?\s+)?"
    r"|translate(?:\s+early)?\s+[A-Za-z_]\w*\s+"
    r")"
    r"python(?:\s+(?:early|hide|in\s+[A-Za-z_][\w.]*))*\s*:$"
)

IssueKind = Literal[
    "unterminated-string",
    "unclosed-bracket",
    "mismatched-bracket",
    "dangling-continuation",
    "unexpected-indent",
    "inconsistent-dedent",
    "missing-body",
    "missing-colon",
    # Statement grammar.
    "invalid-label-name",
    "invalid-screen-name",
    "invalid-transform-name",
    "empty-condition",
    "invalid-for-statement",
    "invalid-jump-target",
    "missing-menu-colon",
    # Python blocks.
    "python-syntax-error",
    "python-indentation-error",
    "python-unterminated-string",
    # Screen language.
    "invalid-screen-element",
    "missing-screen-colon",
    "invalid-screen-use",
    "invalid-screen-statement",
    # ATL.
    "invalid-atl-statement",
    "missing-atl-colon",
    "invalid-atl-duration",
    "invalid-atl-block",
]

MAX_SYNTAX_ISSUES = 100

# Statements that always use a colon and an indented block.  ``style``,
# ``image`` and ``layeredimage`` are intentionally absent because they also
# have valid one-line forms, and screen-language elements are skipped entirely.
_REQUIRES_COLON = frozenset(
    {
        "elif",
        "else",
        "for",
        "if",
        "init",
        "label",
        "menu",
        "python",
        "screen",
        "testcase",
        "transform",
        "translate",
        "while",
    }
)

# Blocks whose bodies are not Ren'Py statements.  Missing-colon checks are
# disabled inside them to avoid flagging screen-language ``label`` elements,
# ATL bodies or Python code.
_NON_STATEMENT_BLOCKS = frozenset(
    {"layeredimage", "python", "screen", "style", "transform"}
)


@dataclass(frozen=True)
class SyntaxIssue:
    """One syntax error with source-character offsets."""

    line: int
    character: int
    end_line: int
    end_character: int
    message: str
    kind: IssueKind


@dataclass
class _OpenBlock:
    line: LogicalLine
    body_indent: int | None = None
    synthetic: bool = False


def syntax_issues(source: str, analysis: Analysis) -> list[SyntaxIssue]:
    """Return conservative syntax issues for one document."""
    raw_lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lexical = scan_source(source)
    lexical_lines = {issue.line for issue in lexical}
    issues = [_from_scan(issue) for issue in lexical]
    issues.extend(
        issue
        for issue in _block_issues(analysis, raw_lines)
        if issue.line not in lexical_lines
    )

    unique: dict[tuple[int, int, int, str], SyntaxIssue] = {}
    for issue in issues:
        key = (issue.line, issue.character, issue.end_character, issue.kind)
        unique.setdefault(key, issue)

    return sorted(
        unique.values(), key=lambda issue: (issue.line, issue.character, issue.kind)
    )[:MAX_SYNTAX_ISSUES]


def _from_scan(issue: ScanIssue) -> SyntaxIssue:
    return SyntaxIssue(
        line=issue.line,
        character=issue.character,
        end_line=issue.line,
        end_character=issue.end_character,
        message=issue.message,
        kind=issue.kind,
    )


def _block_issues(analysis: Analysis, raw_lines: list[str]) -> list[SyntaxIssue]:
    issues: list[SyntaxIssue] = []
    stack: list[_OpenBlock] = []
    previous: LogicalLine | None = None

    for line in analysis.lines:
        if line.kind != "code":
            continue

        line_has_issue = False

        if previous is None:
            if line.indent > 0:
                issues.append(
                    _indent_issue(
                        line,
                        raw_lines,
                        "Unexpected indentation at the start of the file.",
                        "unexpected-indent",
                    )
                )
                line_has_issue = True
        else:
            while stack and line.indent <= stack[-1].line.indent:
                _close_block(stack.pop(), raw_lines, issues)

            parent = stack[-1] if stack else None
            if parent is None:
                if line.indent != 0:
                    issues.append(
                        _indent_issue(
                            line,
                            raw_lines,
                            "Unexpected indentation; this line is not inside a block.",
                            "unexpected-indent",
                        )
                    )
                    line_has_issue = True
            elif parent.body_indent is None:
                parent.body_indent = line.indent
            elif line.indent != parent.body_indent:
                if line.indent > parent.body_indent:
                    issues.append(
                        _indent_issue(
                            line,
                            raw_lines,
                            "Unexpected indentation; the previous line does not "
                            "open a block.",
                            "unexpected-indent",
                        )
                    )
                else:
                    issues.append(
                        _indent_issue(
                            line,
                            raw_lines,
                            "Unindent does not match any outer indentation level.",
                            "inconsistent-dedent",
                        )
                    )
                line_has_issue = True

        if (
            not line_has_issue
            and line.first_word in _REQUIRES_COLON
            and not line.opens_block
            and not _is_one_line_statement(line)
            and not _skips_colon_check(stack)
            and not mask_code(line.text).rstrip().endswith(":")
        ):
            issues.append(
                _statement_issue(
                    line,
                    raw_lines,
                    f"Expected ':' at the end of the {line.first_word} statement.",
                    "missing-colon",
                )
            )
            # Treat the intended body as indented so one missing colon does not
            # produce an "unexpected indent" error for every following line.
            stack.append(_OpenBlock(line=line, synthetic=True))

        if line.opens_block:
            stack.append(_OpenBlock(line=line))
        previous = line

    while stack:
        _close_block(stack.pop(), raw_lines, issues)

    return issues


def _close_block(
    block: _OpenBlock, raw_lines: list[str], issues: list[SyntaxIssue]
) -> None:
    if block.body_indent is None and not block.synthetic:
        issues.append(
            _statement_issue(
                block.line,
                raw_lines,
                "Expected an indented block after this statement.",
                "missing-body",
            )
        )


def _is_one_line_statement(line: LogicalLine) -> bool:
    # ``init offset = 1`` is a valid one-line statement without a block.
    words = line.text.split()
    return len(words) > 1 and words[0] == "init" and words[1].startswith("offset")


def _skips_colon_check(stack: list[_OpenBlock]) -> bool:
    for block in stack:
        word = block.line.first_word
        if word in _NON_STATEMENT_BLOCKS or is_python_header(block.line.text):
            return True
    return False


def is_python_header(text: str) -> bool:
    """True for ``python:``, ``init python:`` and related block headers."""
    code = text.split("#", 1)[0].strip()
    return _PYTHON_HEADER.match(code) is not None


def _indent_issue(
    line: LogicalLine,
    raw_lines: list[str],
    message: str,
    kind: IssueKind,
) -> SyntaxIssue:
    raw = raw_lines[line.start_line] if line.start_line < len(raw_lines) else ""
    leading = len(raw) - len(raw.lstrip(" \t"))
    end = leading if leading > 0 else min(1, len(raw))
    return SyntaxIssue(
        line=line.start_line,
        character=0,
        end_line=line.start_line,
        end_character=end,
        message=message,
        kind=kind,
    )


def _statement_issue(
    line: LogicalLine,
    raw_lines: list[str],
    message: str,
    kind: IssueKind,
) -> SyntaxIssue:
    raw = raw_lines[line.start_line] if line.start_line < len(raw_lines) else ""
    leading = len(raw) - len(raw.lstrip(" \t"))
    end = len(raw.rstrip())
    if end <= leading:
        end = min(leading + 1, len(raw))
    return SyntaxIssue(
        line=line.start_line,
        character=leading,
        end_line=line.start_line,
        end_character=end,
        message=message,
        kind=kind,
    )


def normalized_lines(source: str) -> list[str]:
    """Split ``source`` into physical lines with normalized newlines."""
    return source.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def logical_text(raw_lines: Sequence[str], line: LogicalLine) -> str:
    """Join a logical line's physical lines, keeping continuation whitespace."""
    if not raw_lines or line.start_line >= len(raw_lines):
        return line.text
    end = min(line.end_line, len(raw_lines) - 1)
    return " ".join(
        part.strip() for part in raw_lines[line.start_line : end + 1]
    ).strip()


def leading_width(raw: str) -> int:
    """Number of leading whitespace characters on ``raw``."""
    return len(raw) - len(raw.lstrip(" \t"))


def make_issue(
    line: int,
    raw_lines: Sequence[str],
    start: int,
    end: int,
    message: str,
    kind: IssueKind,
) -> SyntaxIssue:
    """Build an issue with a clamped source range on one physical line."""
    raw = raw_lines[line] if 0 <= line < len(raw_lines) else ""
    start = max(0, min(start, len(raw)))
    end = max(start, min(end, len(raw)))
    return SyntaxIssue(
        line=line,
        character=start,
        end_line=line,
        end_character=end,
        message=message,
        kind=kind,
    )


def finalize_issues(issues: Iterable[SyntaxIssue]) -> list[SyntaxIssue]:
    """Deduplicate and sort issues, capped at :data:`MAX_SYNTAX_ISSUES`."""
    unique: dict[tuple[int, int, int, str], SyntaxIssue] = {}
    for issue in issues:
        key = (issue.line, issue.character, issue.end_character, issue.kind)
        unique.setdefault(key, issue)
    return sorted(
        unique.values(), key=lambda issue: (issue.line, issue.character, issue.kind)
    )[:MAX_SYNTAX_ISSUES]


def body_lines(
    analysis: Analysis, predicate: Callable[[LogicalLine], bool]
) -> set[int]:
    """Physical lines inside blocks whose header matches ``predicate``."""
    result: set[int] = set()
    for block in analysis.blocks:
        if predicate(block.line):
            result.update(range(block.line.start_line + 1, block.end_line + 1))
    return result
