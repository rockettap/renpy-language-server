"""Tests for conservative syntax diagnostics."""

from renpy_language_server.analysis import analyze
from renpy_language_server.scanner import scan_source
from renpy_language_server.syntax import SyntaxIssue, syntax_issues


def issues(source: str) -> list[SyntaxIssue]:
    return syntax_issues(source, analyze(source))


def kinds(source: str) -> list[str]:
    return [issue.kind for issue in issues(source)]


def test_valid_two_and_four_space_files_are_quiet() -> None:
    two = "label start:\n  e 'Hi.'\n  return\n"
    four = "label start:\n    e 'Hi.'\n    return\n"

    assert issues(two) == []
    assert issues(four) == []


def test_valid_multiline_strings_brackets_and_continuations_are_quiet() -> None:
    source = (
        "label start:\n"
        "    e 'Hello\n"
        "world'\n"
        '    e """A\n'
        'multi-line string"""\n'
        "    $ values = [\n"
        "        1,\n"
        "        2,\n"
        "    ]\n"
        "    $ total = 1 + \\\n"
        "        2\n"
        "    return\n"
    )

    assert issues(source) == []


def test_quotes_and_brackets_inside_comments_are_ignored() -> None:
    source = 'label start:\n    # e "unterminated (\n    return\n'
    assert issues(source) == []


def test_unterminated_string_reports_the_opening_delimiter() -> None:
    source = 'label start:\n    e "Hi\n'
    result = issues(source)

    assert [issue.kind for issue in result] == ["unterminated-string"]
    assert result[0].line == 1
    assert result[0].character == 6
    assert result[0].end_character == 7


def test_unterminated_triple_quote_covers_the_delimiter() -> None:
    result = issues('label start:\n    e """Hi\n')

    assert [issue.kind for issue in result] == ["unterminated-string"]
    assert result[0].character == 6
    assert result[0].end_character == 9


def test_escaped_quotes_do_not_open_a_string() -> None:
    assert issues('label start:\n    $ x = "escaped \\" quote"\n    return\n') == []


def test_unclosed_brackets_are_reported() -> None:
    result = issues("label start:\n    $ x = (1 + [2\n    return\n")

    assert [issue.kind for issue in result] == ["unclosed-bracket", "unclosed-bracket"]
    assert {issue.line for issue in result} == {1}


def test_mismatched_bracket_is_reported_at_the_closer() -> None:
    result = issues("label start:\n    $ x = (1]\n    return\n")

    assert [issue.kind for issue in result] == ["mismatched-bracket"]
    assert result[0].character == 12
    assert result[0].end_character == 13


def test_unmatched_closing_bracket_is_reported() -> None:
    result = issues("label start:\n    $ x = 1)\n    return\n")

    assert [issue.kind for issue in result] == ["mismatched-bracket"]
    assert result[0].character == 11


def test_dangling_continuation_at_end_of_file_is_reported() -> None:
    result = issues("label start:\n    $ x = 1 + \\\n")

    assert [issue.kind for issue in result] == ["dangling-continuation"]
    assert result[0].line == 1


def test_indented_first_statement_is_reported() -> None:
    result = issues("    label start:\n        return\n")

    assert [issue.kind for issue in result] == ["unexpected-indent"]
    assert result[0].line == 0


def test_unexpected_indentation_after_a_statement_is_reported() -> None:
    source = 'label start:\n    e "Hi."\n        return\n'
    assert kinds(source) == ["unexpected-indent"]


def test_dedent_must_match_an_outer_block() -> None:
    source = 'label start:\n    e "Hi."\n  return\n'
    result = issues(source)

    assert [issue.kind for issue in result] == ["inconsistent-dedent"]
    assert result[0].line == 2


def test_missing_body_at_end_of_file_is_reported() -> None:
    result = issues("label start:\n")

    assert [issue.kind for issue in result] == ["missing-body"]
    assert result[0].line == 0


def test_missing_body_before_a_same_indent_statement_is_reported() -> None:
    source = "label start:\nlabel next:\n    return\n"

    assert kinds(source) == ["missing-body"]


def test_comment_only_body_is_not_a_body() -> None:
    source = "label start:\n    # only a comment\nlabel next:\n    return\n"

    assert kinds(source) == ["missing-body"]


def test_missing_colon_is_reported_without_cascading() -> None:
    source = "label start\n    return\n"

    assert kinds(source) == ["missing-colon"]


def test_missing_colon_ignores_colons_in_strings_and_comments() -> None:
    string_colon = 'label start:\n    if "a:b"\n        pass\n'
    comment_colon = "label start:\n    if x # a: b\n        pass\n"

    assert kinds(string_colon) == ["missing-colon"]
    assert kinds(comment_colon) == ["missing-colon"]


def test_init_offset_is_a_valid_one_line_statement() -> None:
    source = "init offset = 1\ninit   offset = 2\nlabel start:\n    return\n"

    assert issues(source) == []


def test_screen_language_and_atl_are_not_treated_as_statements() -> None:
    source = (
        "screen menu():\n"
        '    label "A label element"\n'
        "    if True:\n"
        '        text "Hi"\n'
        "\n"
        "transform bounce:\n"
        "    xalign 0.5\n"
        "    linear 1.0 xalign 1.0\n"
    )

    assert issues(source) == []


def test_python_blocks_are_not_checked_for_renpy_colons() -> None:
    source = (
        "init python:\n"
        "    label = 1\n"
        "    if label:\n"
        "        pass\n"
        "    for item in []:\n"
        "        pass\n"
    )

    assert issues(source) == []


def test_crlf_input_keeps_its_offsets() -> None:
    source = 'label start:\r\n    $ x = "😀" + (1\r\n    return\r\n'
    result = issues(source)

    assert [issue.kind for issue in result] == ["unclosed-bracket"]
    assert result[0].line == 1
    assert result[0].character == 16


def test_scan_source_reports_lexical_errors_without_analysis() -> None:
    result = scan_source('label start:\n    e "Hi\n')

    assert [issue.kind for issue in result] == ["unterminated-string"]
    assert result[0].line == 1
