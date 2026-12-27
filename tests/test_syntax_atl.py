"""Tests for ATL syntax diagnostics."""

from renpy_language_server.analysis import analyze
from renpy_language_server.syntax_atl import atl_issues


def kinds(source: str, warpers: frozenset[str] | None = None) -> list[str]:
    if warpers is None:
        return [issue.kind for issue in atl_issues(source, analyze(source))]
    return [issue.kind for issue in atl_issues(source, analyze(source), warpers)]


def test_valid_transform_and_image_atl_are_quiet() -> None:
    source = (
        "transform bounce:\n"
        "    xalign 0.5\n"
        "    linear 1.0 xalign 1.0\n"
        "    block:\n"
        "        pause 1.0\n"
        "    parallel:\n"
        "        ease 0.5 alpha 0.0\n"
        "    choice:\n"
        "        pass\n"
        "    on show:\n"
        "        alpha 0.0\n"
        "        linear 0.2 alpha 1.0\n"
        "\n"
        "image eileen:\n"
        '    "eileen.png"\n'
        "    xalign 0.5\n"
    )

    assert kinds(source) == []


def test_expression_arguments_remain_quiet() -> None:
    source = (
        "transform bounce:\n"
        "    xpos position\n"
        "    linear delay xpos 0.0\n"
        "    repeat 2\n"
        "    contains some_displayable\n"
    )

    assert kinds(source) == []


def test_atl_blocks_need_a_colon() -> None:
    assert kinds("transform bounce:\n    block\n") == ["missing-atl-colon"]
    assert kinds("transform bounce:\n    parallel\n") == ["missing-atl-colon"]


def test_atl_warper_statements_need_a_duration() -> None:
    assert kinds("transform bounce:\n    linear\n") == ["invalid-atl-duration"]
    assert kinds("transform bounce:\n    easein_quad\n") == ["invalid-atl-duration"]


def test_unknown_atl_warper_is_reported() -> None:
    source = "transform bounce:\n    easein_bogus 1.0 xalign 1.0\n"

    assert kinds(source) == ["invalid-atl-statement"]


def test_unknown_atl_block_is_reported() -> None:
    source = "transform bounce:\n    frobnicate:\n        xalign 0.5\n"

    assert kinds(source) == ["invalid-atl-block"]


def test_custom_warpers_are_accepted() -> None:
    source = "transform bounce:\n    my_warp 1.0 xalign 1.0\n"

    assert kinds(source, frozenset({"my_warp"})) == []


def test_on_statement_needs_an_event() -> None:
    assert kinds("transform bounce:\n    on:\n        pass\n") == [
        "invalid-atl-statement"
    ]


def test_shader_uniforms_and_modern_properties_are_accepted() -> None:
    source = (
        "transform bounce:\n"
        '    shader "custom.sl"\n'
        "    mesh True\n"
        "    mipmap True\n"
        "    corner1 (0, 0)\n"
        "    u_brightness 1.0 0.0 0.0 1.0\n"
    )

    assert kinds(source) == []
