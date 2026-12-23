"""The system prompt: project context, the command timeout, the skills catalog
and the optional commit attribution."""

from pathlib import Path

import pytest

from koding_agent.core import DEFAULT_COMMAND_TIMEOUT, Context
from koding_agent.core.prompts import (
    CO_AUTHOR_ENV,
    CO_AUTHOR_PROMPT,
    SKILLS_PROMPT,
    build_system_prompt,
    commit_trailer,
)


@pytest.mark.parametrize("with_context", [False, True])
def test_system_prompt_includes_context(tmp_path: Path, with_context: bool) -> None:
    path = tmp_path / "AGENTS.md"
    prompt = build_system_prompt(
        Context(path, "be nice") if with_context else None, cwd=Path.cwd()
    )
    assert prompt.startswith(build_system_prompt(cwd=Path.cwd()))
    assert (f"## {path}" in prompt and "be nice" in prompt) == with_context


@pytest.mark.parametrize(
    "command_timeout,shown",
    [(DEFAULT_COMMAND_TIMEOUT, "120s"), (7, "7s"), (2.5, "2.5s")],
)
def test_system_prompt_announces_the_command_timeout(
    command_timeout: float, shown: str
) -> None:
    """The model is told the limit the harness enforces, not a hard-coded one."""
    prompt = build_system_prompt(command_timeout=command_timeout, cwd=Path.cwd())
    assert f"a command is killed after {shown}" in prompt


@pytest.mark.parametrize("catalog", ["", "- pdf: Work with PDFs"])
def test_system_prompt_lists_skills_only_when_there_are_some(catalog: str) -> None:
    prompt = build_system_prompt(None, catalog, cwd=Path.cwd())
    assert prompt.startswith(build_system_prompt(cwd=Path.cwd()))
    assert (SKILLS_PROMPT in prompt and catalog in prompt) == bool(catalog)


def test_system_prompt_names_the_working_directory(tmp_path: Path) -> None:
    """The model is told where commands start, so it need not cd there first."""
    assert f"working directory, `{tmp_path}`" in build_system_prompt(cwd=tmp_path)


BOT = "koding-agent[bot] <372680639+koding-agent[bot]@users.noreply.github.com>"


@pytest.mark.parametrize("value,identity", [(BOT, BOT), (f"  {BOT}  ", BOT)])
def test_system_prompt_adds_the_co_author_trailer(
    monkeypatch: pytest.MonkeyPatch, value: str, identity: str
) -> None:
    """The identity is used verbatim, so the trailer matches a verified account."""
    monkeypatch.setenv(CO_AUTHOR_ENV, value)
    prompt = build_system_prompt(cwd=Path.cwd())
    assert f"Co-authored-by: {identity}" in prompt


@pytest.mark.parametrize("value", [None, "", "   "])
def test_system_prompt_omits_the_trailer_when_unset(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    """Unset or blank is the default, so nothing about commits enters the prompt."""
    if value is None:
        monkeypatch.delenv(CO_AUTHOR_ENV, raising=False)
    else:
        monkeypatch.setenv(CO_AUTHOR_ENV, value)
    prompt = build_system_prompt(cwd=Path.cwd())
    assert CO_AUTHOR_PROMPT not in prompt and "Co-authored-by" not in prompt


def test_commit_trailer_reads_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(CO_AUTHOR_ENV, "bot <bot@example.com>")
    assert commit_trailer() == "bot <bot@example.com>"
    monkeypatch.setenv(CO_AUTHOR_ENV, "  ")
    assert commit_trailer() is None
