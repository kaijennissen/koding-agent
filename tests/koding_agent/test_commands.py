"""Prompt commands are recognised by shape: `/name [args]` and `!cmd`, never prose."""

import pytest

from koding_agent.commands import canonical, parse_bang, parse_slash


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("/new", ("new", ""), id="bare-command"),
        pytest.param("/model gpt-5", ("model", "gpt-5"), id="command-with-arg"),
        pytest.param("/model   a b  ", ("model", "a b"), id="args-are-stripped"),
        pytest.param("/etc/hosts is missing", None, id="path-is-not-command"),
        pytest.param("hello /new", None, id="slash-not-at-start"),
        pytest.param("/", None, id="lone-slash"),
        pytest.param("/ new", None, id="empty-name"),
        pytest.param("new", None, id="no-slash"),
        pytest.param(
            "/new\nmore text", ("new", "more text"), id="newline-separates-args"
        ),
        pytest.param("/new\tfoo", ("new", "foo"), id="tab-separates-args"),
        pytest.param(
            "/new /etc/hosts", ("new", "/etc/hosts"), id="path-in-args-is-fine"
        ),
        pytest.param("/new\n/etc/hosts", ("new", "/etc/hosts"), id="newline-then-path"),
        pytest.param("/model a\nb", ("model", "a\nb"), id="args-keep-inner-newlines"),
        pytest.param("//", None, id="double-slash"),
    ],
)
def test_parse_slash(text: str, expected: tuple[str, str] | None) -> None:
    assert parse_slash(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("!ls", ("ls", True), id="bang"),
        pytest.param("!!ls", ("ls", False), id="double-bang"),
        pytest.param("  !ls", ("ls", True), id="leading-whitespace-is-ignored"),
        pytest.param(
            "!printf x\\ ", ("printf x\\ ", True), id="trailing-whitespace-is-kept"
        ),
        pytest.param("! ls", (" ls", True), id="space-after-bang"),
        pytest.param("!", ("", True), id="bare-bang"),
        pytest.param("!!", ("", False), id="bare-double-bang"),
        pytest.param("!!!ls", ("!ls", False), id="third-bang-is-the-command"),
        pytest.param("hello!", None, id="bang-not-at-start"),
        pytest.param("ls", None, id="no-bang"),
    ],
)
def test_parse_bang(text: str, expected: tuple[str, bool] | None) -> None:
    assert parse_bang(text) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [("clear", "new"), ("new", "new"), ("nope", "nope")],
)
def test_canonical(name: str, expected: str) -> None:
    assert canonical(name) == expected
