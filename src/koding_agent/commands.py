"""Shared prompt-command parsing (`/name`, `!cmd`) and alias resolution for the front ends.

Pure functions only: no Textual, no state.
"""

import re

ALIASES = {"clear": "new"}

_SLASH = re.compile(r"/([^\s/]+)(?:\s+(.*))?", re.DOTALL)


def parse_slash(text: str) -> tuple[str, str] | None:
    """Split `/name [args]` into `(name, args)`, or None if it isn't a command.

    A command starts with `/` followed by a non-empty name. Any whitespace
    (space, tab, newline) separates the name from the args, which may span
    lines. A first word that contains another `/` is a path (`/etc/hosts`),
    not a command.
    """
    match = _SLASH.fullmatch(text)
    if match is None:
        return None
    return match[1], (match[2] or "").strip()


def parse_bang(text: str) -> tuple[str, bool] | None:
    """Split `!cmd` / `!!cmd` into `(cmd, visible)`, or None if it isn't one.

    `visible` says whether the model should see the output (`!`) or not (`!!`).
    `cmd` keeps trailing whitespace, which can be shell syntax (an escaped
    space); it may be blank while the user is still typing.
    """
    text = text.lstrip()
    if not text.startswith("!"):
        return None
    return text.removeprefix("!").removeprefix("!"), not text.startswith("!!")


def canonical(name: str) -> str:
    """Resolve a command alias to its command name; other names pass through."""
    return ALIASES.get(name, name)
