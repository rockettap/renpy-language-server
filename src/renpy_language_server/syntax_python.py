"""Python syntax checks for the opt-in ``syntax_python`` rule.

Only ``python:`` blocks and ``$`` statements are parsed, and only with
:func:`ast.parse`; nothing is imported or executed.  Python 2-only constructs
are skipped so old projects stay quiet when the rule is enabled.
"""

import ast
import re
from collections.abc import Iterator, Sequence

from .analysis import Analysis
from .syntax import (
    IssueKind,
    SyntaxIssue,
    body_lines,
    finalize_issues,
    is_python_header,
    leading_width,
    normalized_lines,
)

MAX_PYTHON_UNIT_CHARS = 200_000
MAX_PYTHON_ISSUES = 20

_PY2_PATTERNS = (
    re.compile(r"(?m)^\s*print\s+(?!\()"),
    re.compile(r"(?m)^\s*print\s*>>"),
    re.compile(r"(?m)^\s*exec\s+[^(\s]"),
    re.compile(r"(?m)^\s*except\s+[^:\n]+,\s*[A-Za-z_]\w*\s*:"),
    re.compile(r"(?m)^\s*raise\s+[^,\n]+,\s*\S"),
    re.compile(r"<>"),
    re.compile(r"`[^`]*`"),
    re.compile(r"(?<![\w])[uU][rR][\"']"),
    re.compile(r"(?<![\w])[rR][uU][\"']"),
)


def python_issues(
    source: str,
    analysis: Analysis,
    *,
    skip_lines: frozenset[int] | set[int] = frozenset(),
) -> list[SyntaxIssue]:
    """Return Python syntax issues for one document."""
    raw_lines = normalized_lines(source)
    python_body = body_lines(analysis, lambda line: is_python_header(line.text))
    issues: list[SyntaxIssue] = []

    for unit, mapping in _units(analysis, raw_lines, python_body):
        if len(unit) > MAX_PYTHON_UNIT_CHARS or _looks_python2(unit):
            continue
        issues.extend(_parse(unit, mapping, raw_lines, skip_lines))
        if len(issues) >= MAX_PYTHON_ISSUES:
            break

    return finalize_issues(issues)[:MAX_PYTHON_ISSUES]


def _units(
    analysis: Analysis, raw_lines: Sequence[str], python_body: set[int]
) -> Iterator[tuple[str, list[tuple[int, int]]]]:
    for block in analysis.blocks:
        if not is_python_header(block.line.text):
            continue
        unit = _block_unit(block.line.start_line + 1, block.end_line, raw_lines)
        if unit is not None:
            yield unit

    for line in analysis.lines:
        if line.kind != "code" or line.first_word != "$":
            continue
        if line.start_line in python_body:
            continue
        unit = _dollar_unit(line.start_line, line.end_line, raw_lines)
        if unit is not None:
            yield unit


def _block_unit(
    start: int, end: int, raw_lines: Sequence[str]
) -> tuple[str, list[tuple[int, int]]] | None:
    if end < start:
        return None
    body = list(raw_lines[start : end + 1])
    first = next(
        (line for line in body if line.strip() and not line.lstrip().startswith("#")),
        None,
    )
    if first is None:
        return None

    prefix = first[: leading_width(first)]
    unit_lines: list[str] = []
    mapping: list[tuple[int, int]] = []
    for offset, raw in enumerate(body):
        if raw.startswith(prefix):
            unit_lines.append(raw[len(prefix) :])
            mapping.append((start + offset, len(prefix)))
        else:
            unit_lines.append(raw)
            mapping.append((start + offset, 0))
    return "\n".join(unit_lines), mapping


def _dollar_unit(
    start: int, end: int, raw_lines: Sequence[str]
) -> tuple[str, list[tuple[int, int]]] | None:
    raw = raw_lines[start]
    indent = leading_width(raw)
    text = raw[indent:]
    if not text.startswith("$"):
        return None

    code = text[1:]
    stripped = code.lstrip()
    column = indent + 1 + (len(code) - len(stripped))
    unit_lines = [stripped]
    mapping = [(start, column)]
    for index in range(start + 1, end + 1):
        unit_lines.append(raw_lines[index])
        mapping.append((index, 0))
    return "\n".join(unit_lines), mapping


def _parse(
    unit: str,
    mapping: Sequence[tuple[int, int]],
    raw_lines: Sequence[str],
    skip_lines: frozenset[int] | set[int],
) -> list[SyntaxIssue]:
    try:
        ast.parse(unit)
    except SyntaxError as exc:
        issue = _syntax_issue(exc, mapping, raw_lines)
        if issue is None or issue.line in skip_lines:
            return []
        return [issue]
    except ValueError:
        # Null bytes and similar input are not useful as Python diagnostics.
        return []
    return []


def _syntax_issue(
    exc: SyntaxError,
    mapping: Sequence[tuple[int, int]],
    raw_lines: Sequence[str],
) -> SyntaxIssue | None:
    if not mapping:
        return None

    start_line, start_char = _position(mapping, exc.lineno, exc.offset)
    end_line, end_char = _position(
        mapping,
        exc.end_lineno if exc.end_lineno is not None else exc.lineno,
        exc.end_offset if exc.end_offset is not None else (exc.offset or 1) + 1,
    )

    raw = raw_lines[start_line] if start_line < len(raw_lines) else ""
    if start_char >= len(raw) and raw:
        start_char = len(raw) - 1
    if end_line == start_line and end_char <= start_char:
        end_char = min(len(raw), start_char + 1)

    message, kind = _message_and_kind(exc)
    return SyntaxIssue(
        line=start_line,
        character=start_char,
        end_line=end_line,
        end_character=end_char,
        message=message,
        kind=kind,
    )


def _position(
    mapping: Sequence[tuple[int, int]], line: int | None, offset: int | None
) -> tuple[int, int]:
    index = max(0, min((line or 1) - 1, len(mapping) - 1))
    source_line, column = mapping[index]
    return source_line, column + max((offset or 1) - 1, 0)


def _message_and_kind(exc: SyntaxError) -> tuple[str, IssueKind]:
    detail = exc.msg or "invalid syntax"
    if isinstance(exc, IndentationError):
        return f"Python indentation error: {detail}.", "python-indentation-error"
    if "unterminated string" in detail or "EOF while scanning" in detail:
        return (
            f"Python string is not terminated: {detail}.",
            "python-unterminated-string",
        )
    return f"Python syntax error: {detail}.", "python-syntax-error"


def _looks_python2(unit: str) -> bool:
    return any(pattern.search(unit) for pattern in _PY2_PATTERNS)
