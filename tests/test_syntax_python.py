"""Tests for Python syntax diagnostics."""

from renpy_language_server.analysis import analyze
from renpy_language_server.syntax_python import python_issues


def kinds(source: str) -> list[str]:
    return [issue.kind for issue in python_issues(source, analyze(source))]


def test_valid_python_blocks_are_quiet() -> None:
    source = (
        "init python:\n"
        "    @decorator\n"
        "    class Foo:\n"
        "        def bar(self):\n"
        "            return [x for x in range(3)]\n"
        "\n"
        "python early:\n"
        "    value = '''a multi-line\n"
        "    string'''\n"
    )

    assert kinds(source) == []


def test_invalid_python_block_is_reported() -> None:
    assert kinds("init python:\n    x = (\n") == ["python-syntax-error"]


def test_invalid_dollar_statement_is_reported() -> None:
    assert kinds("label start:\n    $ x =\n") == ["python-syntax-error"]


def test_multi_line_dollar_statement_is_supported() -> None:
    source = (
        "label start:\n    $ values = [\n        1,\n        2,\n    ]\n    return\n"
    )

    assert kinds(source) == []


def test_python_indentation_errors_are_reported() -> None:
    source = "init python:\n    x = 1\n   y = 2\n"

    assert kinds(source) == ["python-indentation-error"]


def test_unterminated_python_string_is_reported() -> None:
    assert kinds('init python:\n    x = "abc\n') == ["python-unterminated-string"]


def test_python_two_only_constructs_remain_quiet() -> None:
    source = (
        "init python:\n"
        '    print "hello"\n'
        "    try:\n"
        "        pass\n"
        "    except Exception, error:\n"
        "        pass\n"
    )

    assert kinds(source) == []


def test_python_two_old_string_prefixes_remain_quiet() -> None:
    assert kinds('init python:\n    x = ur"path"\n') == []


def test_statements_named_python_are_not_python_blocks() -> None:
    source = "label python:\n    if x == 1:\n        pass\n"
    assert kinds(source) == []

    screen = "screen python:\n    text 'Hi'\n"
    assert kinds(screen) == []


def test_python_header_with_a_trailing_comment_is_parsed() -> None:
    assert kinds("init python:  # setup\n    x =\n") == ["python-syntax-error"]


def test_crlf_offsets_are_preserved() -> None:
    source = "label start:\r\n    $ x = (\r\n"
    result = python_issues(source, analyze(source))

    assert [issue.kind for issue in result] == ["python-syntax-error"]
    assert result[0].line == 1


def test_column_zero_comment_does_not_set_block_indentation() -> None:
    source = "init python:\n# comment\n    x = 1\n"

    assert kinds(source) == []


def test_over_indented_comment_does_not_set_block_indentation() -> None:
    source = "init python:\n        # comment\n    x = 1\n"

    assert kinds(source) == []
