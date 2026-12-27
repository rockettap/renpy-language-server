# Syntax Error Highlighting — Implementation Plan

> Status: milestones M1 (lexical) and M2 (block structure) are implemented.
> M3 (Python blocks) and M4 (screen/ATL grammar) remain optional follow-ups.

## Goal

Report malformed Ren'Py source as LSP `Error` diagnostics so editors draw red
squiggles ("syntax highlighting" for errors), without turning the server into a
full Ren'Py parser and without changing formatter, indexing or navigation
behaviour.

The feature is delivered through `textDocument/publishDiagnostics`, which the
server already uses. No new LSP capability is required.

## Current state

| Area | Current behaviour |
| --- | --- |
| `scanner.py` | Tracks quotes, brackets and trailing backslashes across physical lines. It never reports errors and clamps mismatched closers with `depth = max(0, depth - 1)`. |
| `analysis.py` | Builds logical lines and the block tree. It never reports errors. |
| `diagnostics.py` | Publishes rule-based diagnostics. Rules live in `_RULE_CODES`, are dispatched in `diagnostics_for_document`, and each has a configurable `error` / `warning` / `off` severity. |
| `settings.py` | `DEFAULT_DIAGNOSTIC_RULES` decides defaults; `_coerce` accepts only known rule keys. |
| `server.py` | Publishes on open, save, configuration and workspace events; debounces `didChange` by 250 ms. |
| Tests | `tests/test_diagnostics.py`, `tests/test_pipeline.py`, `tests/test_server_e2e.py`. |

There is no `syntax` rule today. The existing `indentation` rule catches some
structural mistakes, but it is a style warning and can be disabled
independently.

## Design

### 1. Add one configurable `syntax` rule

- Rule key: `syntax`
- Diagnostic codes: issue-specific names such as `unexpected-indentation`,
  `missing-block-body`, `missing-colon`, `unterminated-string` and
  `unclosed-bracket` (the LSP `source` remains `renpy-language-server`)
- Default severity: `error` for unambiguous lexical/structural errors.
  Grammar-only checks can start as `warning` under the same rule or as
  separate opt-in rules later.
- Users can still disable it with `diagnostic_rules: {"syntax": "off"}`.

A single setting key keeps configuration simple while each issue carries a
specific code, similar to basedpyright's `reportUnusedImport` style.

### 2. New pure module: `src/renpy_language_server/syntax.py`

The module must not import `lsprotocol`; it returns plain data and stays easy
to unit-test.

```python
@dataclass(frozen=True)
class SyntaxIssue:
    line: int
    character: int
    end_line: int
    end_character: int
    message: str
    kind: Literal[
        "unterminated-string",
        "unclosed-bracket",
        "mismatched-bracket",
        "dangling-continuation",
        "unexpected-indent",
        "inconsistent-dedent",
        "missing-body",
        "missing-colon",
        "invalid-statement",
        "python-syntax",
    ]


def syntax_issues(source: str, analysis: Analysis) -> list[SyntaxIssue]:
    """Return conservative syntax issues for one document."""
```

`diagnostics.py` converts each issue to a `types.Diagnostic` with
`severity=_SEVERITIES[severity]`, `source=SOURCE` and the issue-specific code
from `_SYNTAX_CODES`.

### 3. Lexical checks live in `scanner.py`

The scanner is the only module that already understands strings, comments and
brackets. Extend it rather than duplicating the lexer:

- Refactor the inner loop of `scan_line` into a helper that can optionally
  collect positions.
- Add `scan_source(source: str) -> list[ScanIssue]` (or `scan_errors`) that
  walks every physical line and records:
  - opening quote position when a string starts;
  - bracket type and position when an opener is pushed;
  - position of a closer that does not match the top of the bracket stack;
  - quote/bracket/backslash still open at end of file.

`scan_line` keeps its current `State` contract and output so formatter and
analysis behaviour is unchanged. Existing scanner tests must continue to pass.

Detections:

| Kind | Detection | Range |
| --- | --- | --- |
| `unterminated-string` | final `State.quote is not None` | opening delimiter |
| `unclosed-bracket` | final bracket stack non-empty | each unmatched opener |
| `mismatched-bracket` | closer does not match stack top, or closer with empty stack | closer character |
| `dangling-continuation` | final `State.backslash` is true | trailing `\` |

These are safe: a string or bracket that remains open at end of file is always
a syntax error in Ren'Py.

### 4. Structural checks live in `syntax.py`

Use the existing `Analysis` block tree; do not re-parse lines.

Phase 2 checks:

- **Unexpected indent** — a code line whose indent is greater than the current
  block depth's expected indent, when the previous significant line does not
  open a block. Example: an indented first statement, or an extra indented
  statement after a plain `e "..."`.
- **Inconsistent dedent** — a dedent that does not match the indentation of any
  enclosing block or column 0.
- **Missing body** — a line ending in `:` whose next significant line is not
  deeper, or which is the last significant line of the file. Reuse
  `Block.end_line` where possible.
- **Missing colon** — only for a conservative allowlist of block statements
  (`label`, `init`, `screen`, `transform`, `style`, `menu`, `if`, `elif`,
  `else`, `while`, `for`, `python`, `translate`, `testcase`) and only when the
  line has no colon and is not a known single-line form.

Structural checks must skip `comment`, `blank` and `continuation` lines and
must respect tabs expanded to 4 columns, matching `analysis.py`.

### 5. Optional later phases

Phase 3 — statement grammar (warning / opt-in):

- Validate label, screen, image, character and transform names.
- Validate `jump` / `call` target shape, `if` / `elif` conditions, `for`
  targets, `menu` item colons.
- Use the vocabulary already in `completion_data.py` / `index.py`; do not add a
  second keyword list.

Phase 4 — Python blocks (opt-in, e.g. `syntax_python`):

- For `python:` bodies, dedent the body, run `ast.parse`, map
  `SyntaxError.lineno` / `offset` back to the original file, and report.
- For `$` one-liners, parse as a module or `exec` statement.
- Never execute code; cap size; skip Python 2-only constructs unless a
  compatibility mode is enabled.

Phase 5 — screen language and ATL:

- Validate screen element blocks, `use` clauses, ATL blocks and warper syntax.
- Highest false-positive risk; keep opt-in until a real-project corpus is
  quiet.

## Wiring changes

### `diagnostics.py`

- Add `"syntax": "syntax"` to `_RULE_CODES` for dispatch, plus a
  `_SYNTAX_CODES` mapping from issue kind to diagnostic code.
- Add a dispatch branch near the top of the loop in
  `diagnostics_for_document`:
  ```python
  elif rule == "syntax":
      result += syntax_diagnostics(analysis, raw_lines, severity)
  ```
- Add `syntax_diagnostics(...)` that calls `syntax_issues`, converts UTF-16
  positions with `utf16_length`, and returns `types.Diagnostic` objects.
- Suppress duplicate `indentation` diagnostics on lines that already have a
  syntax issue; keep `tabs` separate.
- Sort by `(line, character)` before returning if the rule order would
  otherwise make output unstable.

### `settings.py`

- Add `"syntax": "error"` to `DEFAULT_DIAGNOSTIC_RULES`.
- `DIAGNOSTIC_RULES` is derived, so no further change is needed.
- `_coerce` already accepts any key in `DIAGNOSTIC_RULES`.

### `server.py`

No changes expected: `_publish_diagnostics` already calls
`diagnostics_for_document`, and `didChange` already debounces. Verify that a
syntax error clears after the user fixes the file.

### `code_actions.py`

No auto-fixes in the first iteration. Later, safe fixes could include:

- remove an unmatched closing bracket;
- insert a missing closing quote/bracket at end of line (only when
  unambiguous);
- add an indented body placeholder after a missing body (unsafe to guess;
  likely skip).

Do not offer "fix" actions that delete user code.

## Test plan

### New `tests/test_syntax.py`

Lexical:

- unterminated single, double and triple quotes;
- escaped quotes inside strings;
- brackets and quotes inside comments are ignored;
- balanced nested brackets;
- unclosed `(`, `[`, `{` at EOF;
- mismatched `)` / `]` / `}`;
- trailing backslash at EOF;
- valid multi-line strings and bracket continuations are quiet.

Structural:

- indented first statement;
- extra indentation after a non-block statement;
- dedent to a column that matches no block;
- block opener with no body;
- block opener followed by a same-indent statement;
- valid 2-space and 4-space files are quiet;
- CRLF input;
- UTF-16 positions with non-BMP characters before the error.

### `tests/test_diagnostics.py`

- `syntax` rule is on by default and reports `Error`.
- `{"syntax": "off"}` removes it; `{"syntax": "warning"}` downgrades it.
- No duplicate `indentation` diagnostic on the same line as a syntax error.
- Existing diagnostic expectations remain unchanged for valid fixtures.

### `tests/test_server_e2e.py`

- Open a file with an unterminated string, assert a
  `textDocument/publishDiagnostics` notification contains the syntax code.
- Edit the file to close the string, assert diagnostics become empty.

### Regression corpus

Run syntax checks over every `.rpy` fixture and the project's own test scripts;
assert zero issues. This is the main guard against false positives.

## Documentation

- README: add `syntax` to the `diagnostic_rules` key list and the settings
  table; mention that syntax diagnostics are `error` by default.
- README "Known assumptions and limits": document the single-quote multi-line
  assumption and that a stray quote reports one error at the opening delimiter
  rather than cascading.
- `CHANGELOG.md`: add an `Unreleased` entry.
- No changes to `docs/annotation-policy.md`.

## Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| False positives on valid Ren'Py | Start with only lexical and block-structure checks; keep grammar/Python/screen checks opt-in; validate against a real-project corpus. |
| Cascading errors after one unterminated string | Report only at the opening delimiter and cap issues per file (e.g. 100). |
| Python 2 vs Python 3 syntax | Python parsing is a later opt-in phase, not part of the default rule. |
| Scanner refactor changes formatter output | Keep `scan_line`/`State` behaviour identical; existing scanner and formatter tests are the guard. |
| Performance on large files | Single linear pass plus the existing `analyze` call; cap reported issues. |
| Duplicate squiggles with `indentation` | Suppress the indentation rule on lines with a syntax issue. |

## Suggested milestones

1. **M1 — Lexical errors**: `scan_source`, `syntax.py`, `syntax` rule, tests,
   docs. This is the smallest shippable slice.
2. **M2 — Block structure**: unexpected indent, inconsistent dedent, missing
   body, missing colon for conservative statements.
3. **M3 — Python blocks**: opt-in `ast.parse` diagnostics with position
   mapping.
4. **M4 — Screen/ATL grammar**: opt-in, after corpus validation.

## Acceptance criteria

- A file with an unterminated string, unmatched bracket or empty block shows an
  `Error` diagnostic at the correct UTF-16 range.
- Fixing the error clears the diagnostic on the next publish.
- All existing tests, `ruff check`, `ruff format --check` and `pyright` pass.
- Valid fixtures produce no syntax diagnostics.
- `diagnostic_rules: {"syntax": "off"}` fully disables the feature.
- No new LSP capability or client-side configuration is required.

## Open questions

1. Should `syntax` default to `error` (recommended) or start as `warning` for a
   release while the corpus is validated?
2. Should Python-block validation be part of `syntax` or a separate
   `syntax_python` rule? Recommended: separate opt-in rule.
3. Resolved: syntax diagnostics use issue-specific codes rather than a generic
   `syntax` code.
