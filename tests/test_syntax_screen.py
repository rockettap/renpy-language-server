"""Tests for screen-language syntax diagnostics."""

from renpy_language_server.analysis import analyze
from renpy_language_server.syntax_screen import screen_issues


def kinds(source: str) -> list[str]:
    return [issue.kind for issue in screen_issues(source, analyze(source))]


def test_valid_screen_elements_and_nesting_are_quiet() -> None:
    source = (
        "screen menu():\n"
        "    frame:\n"
        "        background '#000'\n"
        "        vbox:\n"
        '            text "Hi"\n'
        '            textbutton "OK" action Return()\n'
        "    if True:\n"
        '        text "Yes"\n'
        "    for item in items:\n"
        "        text item\n"
        "    use other\n"
    )

    assert kinds(source) == []


def test_unknown_block_element_is_reported() -> None:
    source = "screen menu():\n    frobnicate:\n        text 'Hi'\n"

    assert kinds(source) == ["invalid-screen-element"]


def test_block_statements_need_a_colon() -> None:
    source = "screen menu():\n    if True\n        text 'Hi'\n"

    assert kinds(source) == ["missing-screen-colon"]


def test_screen_conditions_and_for_loops_are_validated() -> None:
    assert kinds("screen menu():\n    if :\n        text 'Hi'\n") == [
        "invalid-screen-statement"
    ]
    assert kinds("screen menu():\n    for item items:\n        text item\n") == [
        "invalid-screen-statement"
    ]


def test_use_clauses_need_a_valid_screen_name() -> None:
    assert kinds("screen menu():\n    use\n") == ["invalid-screen-use"]
    assert kinds("screen menu():\n    use 123\n") == ["invalid-screen-use"]


def test_label_text_elements_are_not_label_statements() -> None:
    assert kinds("screen menu():\n    label 'A label element'\n") == []


def test_properties_are_not_treated_as_elements() -> None:
    source = "screen menu():\n    frame:\n        xalign 0.5\n        padding 4\n"

    assert kinds(source) == []


def test_python_and_atl_sub_blocks_are_delegated() -> None:
    source = (
        "screen menu():\n"
        "    python:\n"
        "        value = 1\n"
        "    transform pulse:\n"
        "        linear 0.2 alpha 0.5\n"
    )

    assert kinds(source) == []


def test_multiline_conditions_loops_and_use_are_quiet() -> None:
    source = (
        "screen menu():\n"
        "    if (\n"
        "        True\n"
        "    ):\n"
        '        text "Yes"\n'
        "    for item in (\n"
        '        ["a"]\n'
        "    ):\n"
        "        text item\n"
        "    use other(\n"
        "        a=1\n"
        "    )\n"
    )

    assert kinds(source) == []


def test_on_statement_needs_an_event() -> None:
    assert kinds("screen menu():\n    on:\n        pass\n") == [
        "invalid-screen-statement"
    ]
