# Syntax Rules — Gap Analysis and Remaining Plan

> Status: phases A–D are implemented as opt-in `syntax_statement`,
> `syntax_python`, `syntax_screen` and `syntax_atl` rules. Phase E
> documentation is part of the same change. The analysis below is kept as the
> design record.

## Verification result

The current syntax implementation is **not complete** against the scope in
`docs/syntax-error-highlighting-plan.md`.

Implemented today:

| Area | Rules | Status |
| --- | --- | --- |
| Lexical | unterminated string, unclosed bracket, mismatched bracket, dangling continuation | Complete |
| Block structure | unexpected indentation, inconsistent dedent, missing body, missing colon | Complete |

Not implemented:

| Area | Planned rules | Status |
| --- | --- | --- |
| Statement grammar | label/screen/image/transform names, `jump`/`call` targets, conditions, `for` targets, menu item colons | Missing |
| Python blocks | `python:` bodies and `$` statements validated with `ast.parse` | Missing |
| Screen language | screen elements, `use` clauses, screen control flow | Missing |
| ATL | ATL statements, blocks, warpers and clauses | Missing |

All current `IssueKind` values are mapped to a diagnostic code, and the
implemented rules have unit and end-to-end coverage. The remaining work is
therefore about **adding rule families**, not fixing broken wiring.

### Deliberate deviation

The original plan listed `style` in the missing-colon allowlist. The
implementation excludes it because `style foo is bar` is a valid one-line
statement without a block. This avoids false positives and should remain the
behaviour.

### Test coverage gaps in the implemented slice

The implementation supports all three bracket pairs, but the tests do not
directly exercise unclosed `{` and mismatched `}`. This is a test-coverage gap,
not a missing rule.

## Scope definition

A static language server cannot reproduce Ren'Py's full parser. Ren'Py allows
runtime-registered custom statements, expression evaluation and Python
semantics that require execution to validate. The remaining plan therefore
targets **conservative, syntax-level checks** that are safe without executing
project code.

## Recommended rollout

Use separate opt-in settings for the new families. Keep the existing `syntax`
rule for lexical and block-structure errors so current users keep their
existing behaviour.

| Setting | Default | Purpose |
| --- | --- | --- |
| `syntax` | `error` | Existing lexical and block-structure checks |
| `syntax_statement` | `off` | Statement argument and declaration shape |
| `syntax_python` | `off` | Python block and `$` syntax via `ast.parse` |
| `syntax_screen` | `off` | Screen-language structure and known elements |
| `syntax_atl` | `off` | ATL statement and block structure |

This allows each family to be validated on real projects independently and
disabled without losing the core syntax checks.

## Phase A — Statement grammar (`syntax_statement`)

### Goal

Validate the shape of common Ren'Py statements without guessing expression
semantics.

### Checks

- Label declarations: non-empty name, valid local/dotted label shape.
- Screen and transform declarations: non-empty identifier and balanced
  parameter list.
- `if` / `elif` / `while`: non-empty condition after the keyword.
- `for`: target and `in` present before the final colon.
- `jump` / `call`: non-empty literal target; `expression` form is allowed.
- `menu`: caption and choice lines end with a colon; do not validate caption
  text.
- `define` / `default`: keep the existing variable-name rules; add only shape
  checks that are not already covered.

### Deliberately out of scope

- Unknown statement keywords. Ren'Py projects can register custom statements
  through `renpy.register_statement`.
- Full Python expression validation inside conditions or arguments.
- Image/character/style name conventions beyond obvious structural errors.

### Data sources

- Statement vocabulary from `completion.py` `_KEYWORDS`.
- Target parsing from `targets.py` / `definition.py`.
- Existing declaration parsing from `index.py` where possible.
- Do not add a second statement-keyword list.

### New diagnostic codes

`invalid-label-name`, `invalid-screen-name`, `invalid-transform-name`,
`empty-condition`, `invalid-for-statement`, `invalid-jump-target`,
`missing-menu-colon`.

### Tests

- Valid labels, local labels, dotted labels.
- Empty and malformed declarations.
- Valid and malformed `jump` / `call` targets.
- Empty conditions and malformed `for` statements.
- Menu captions and choices with and without colons.
- Custom statements must remain quiet.

## Phase B — Python blocks (`syntax_python`)

### Goal

Report Python syntax errors inside `python:` blocks and `$` statements without
executing code.

### Checks

- Collect `python:`, `init python:`, `python early:` and `python in store:`
  bodies.
- Collect `$` statements, including multi-line forms.
- Dedent each body while preserving a line/column mapping back to the original
  file.
- Run `ast.parse` on each unit.
- Map `SyntaxError.lineno`, `offset`, `end_lineno` and `end_offset` back to the
  source document and report one diagnostic per error.
- Cap the parsed source size and the number of reported issues.

### Compatibility

- Ren'Py 8 uses Python 3; older projects may contain Python 2-only syntax.
- Add a setting or detection strategy before enabling by default.
- Never execute imports, decorators or expressions.

### New diagnostic codes

`python-syntax-error`, `python-indentation-error`, `python-unterminated-string`.

### Tests

- Invalid statements and indentation inside `python:` blocks.
- Invalid `$` statements.
- Multi-line `$` and `python:` bodies.
- CRLF and UTF-16 position mapping.
- Valid Python with classes, decorators, comprehensions and strings.
- Python 2-only input remains quiet unless compatibility mode is enabled.

## Phase C — Screen language (`syntax_screen`)

### Goal

Validate screen-language structure and known element names, while leaving
property values and expressions alone.

### Checks

- Screen block body is indented and non-empty.
- Screen element names are in the bundled `screen_elements` vocabulary.
- Block elements such as `frame:`, `vbox:` and `if:` end with a colon.
- `use` targets are non-empty and syntactically valid.
- `if` / `elif` / `else` / `for` structure inside screens.
- `python:` blocks inside screens are delegated to the Python phase.
- Nested screen elements are validated recursively.

### Deliberately out of scope

- Property-value validation and displayable semantics.
- User-defined screen-language extensions.
- Expression parsing inside conditions or actions.

### New diagnostic codes

`invalid-screen-element`, `missing-screen-colon`, `invalid-screen-use`,
`invalid-screen-statement`.

### Tests

- Valid screens with common elements and nested blocks.
- Unknown element names.
- Missing colons on block elements.
- Malformed `use` clauses.
- Valid `label` text elements are not treated as label statements.

## Phase D — ATL (`syntax_atl`)

### Goal

Validate ATL block structure and known ATL statements without evaluating
expressions.

### Checks

- Identify ATL bodies in `transform:` and `image:` blocks.
- Validate block openers and indentation.
- Validate known ATL statements: `block`, `parallel`, `choice`, `contains`,
  `time`, `pause`, `repeat`, `on`, `event`, `function`, `linear`, `ease`,
  `easein`, `easeout` and configured warpers.
- Validate that `linear` / `ease*` statements have a duration argument.
- Keep warper names configurable through `numeric_warpers`.

### Deliberately out of scope

- ATL expression evaluation.
- Displayable and transform semantics.
- User-defined ATL statements.

### New diagnostic codes

`invalid-atl-statement`, `missing-atl-colon`, `invalid-atl-duration`,
`invalid-atl-block`.

### Tests

- Valid `transform` and `image` ATL blocks.
- Nested `block`, `parallel`, `choice` and `on` blocks.
- Missing colons and indentation errors.
- Missing durations and unknown warpers.
- Expression arguments remain quiet.

## Phase E — Integration and release

- Add the new settings to `settings.py` and README.
- Add per-family defaults and update `CHANGELOG.md`.
- Ensure new rules run in `workspace` diagnostics mode.
- Ensure suppression rules avoid duplicate diagnostics with `indentation`,
  `tabs`, `comparison` and the existing `syntax` rule.
- Add a real-project regression corpus and assert zero diagnostics on valid
  files.
- Run `pytest`, `ruff check`, `ruff format --check` and `pyright`.

## Recommended order

1. Phase A — statement grammar. Lowest risk and reuses existing parsers.
2. Phase B — Python blocks. High value and isolated from Ren'Py syntax.
3. Phase C — screen language. Larger vocabulary and higher false-positive risk.
4. Phase D — ATL. Most specialized and highest risk.
5. Phase E — documentation, corpus and release polish.

## Acceptance criteria

- Each new rule family has its own setting and can be disabled independently.
- Valid Ren'Py fixtures produce no new diagnostics.
- Every diagnostic has a specific code, a precise UTF-16 range and a clear
  message.
- No diagnostic requires executing project code.
- The existing `syntax` rule and all current tests remain unchanged in
  behaviour.

## Open questions

1. Should Python compatibility be automatic (detect Python 2 constructs) or
   explicit through a `python_version` setting?
2. Should screen property names be validated in a later phase, or is element
   and block structure enough?
3. Should `syntax_statement` default to `warning` after corpus validation, or
   remain opt-in?
4. Should ATL warper validation reuse `numeric_warpers` or introduce a separate
   `atl_warpers` setting?
