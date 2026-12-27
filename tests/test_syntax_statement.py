"""Tests for statement-grammar syntax diagnostics."""

from renpy_language_server.analysis import analyze
from renpy_language_server.syntax_statement import statement_issues


def kinds(source: str) -> list[str]:
    return [issue.kind for issue in statement_issues(source, analyze(source))]


def test_valid_declarations_are_quiet() -> None:
    source = (
        "label start:\n"
        "    return\n"
        "label .local:\n"
        "    return\n"
        "label chapter.one:\n"
        "    return\n"
        "screen menu():\n"
        "    text 'Hi'\n"
        "transform bounce:\n"
        "    xalign 0.5\n"
    )

    assert kinds(source) == []


def test_invalid_declaration_names_are_reported() -> None:
    assert kinds("label 123:\n    return\n") == ["invalid-label-name"]
    assert kinds("label :\n    return\n") == ["invalid-label-name"]
    assert kinds("screen 123:\n    pass\n") == ["invalid-screen-name"]
    assert kinds("transform 123:\n    pass\n") == ["invalid-transform-name"]


def test_conditions_must_not_be_empty() -> None:
    assert kinds("label start:\n    if :\n        pass\n") == ["empty-condition"]
    assert kinds("label start:\n    elif :\n        pass\n") == ["empty-condition"]
    assert kinds("label start:\n    while :\n        pass\n") == ["empty-condition"]


def test_for_statements_need_a_target_and_an_expression() -> None:
    assert kinds("label start:\n    for i in range(3):\n        pass\n") == []
    assert kinds("label start:\n    for i, j in items:\n        pass\n") == []
    assert kinds("label start:\n    for i items:\n        pass\n") == [
        "invalid-for-statement"
    ]
    assert kinds("label start:\n    for in items:\n        pass\n") == [
        "invalid-for-statement"
    ]
    assert kinds("label start:\n    for i in :\n        pass\n") == [
        "invalid-for-statement"
    ]


def test_jump_and_call_targets() -> None:
    assert kinds("label start:\n    jump other\n") == []
    assert kinds("label start:\n    jump .local\n") == []
    assert kinds("label start:\n    jump expression target\n") == []
    assert kinds("label start:\n    call screen menu\n") == []
    assert kinds("label start:\n    jump\n") == ["invalid-jump-target"]
    assert kinds("label start:\n    call\n") == ["invalid-jump-target"]
    assert kinds("label start:\n    jump 123\n") == ["invalid-jump-target"]


def test_menu_caption_and_choices() -> None:
    source = (
        "label start:\n"
        "    menu:\n"
        '        "What now?"\n'
        '        "Go":\n'
        "            jump other\n"
    )
    assert kinds(source) == []

    missing = (
        "label start:\n"
        "    menu:\n"
        '        "What now?"\n'
        '        "Go"\n'
        "            jump other\n"
    )
    assert kinds(missing) == ["missing-menu-colon"]


def test_custom_statements_remain_quiet() -> None:
    source = "label start:\n    mycustom_statement foo bar\n    return\n"
    assert kinds(source) == []


def test_screen_python_and_atl_bodies_are_skipped() -> None:
    source = (
        "screen menu():\n"
        '    label "A label element"\n'
        "    if True:\n"
        '        text "Hi"\n'
        "init python:\n"
        "    label = 1\n"
        "    for item in []:\n"
        "        pass\n"
        "transform bounce:\n"
        "    linear 1.0 xalign 1.0\n"
    )

    assert kinds(source) == []
