"""Running bash commands, and the observation text the model reads about them."""

import asyncio
import os
import time
from pathlib import Path

import pytest

from koding_agent.core import BashCall, BashResult
from koding_agent.core.limits import MAX_OUTPUT_CHARS
from koding_agent.core.tools.bash import (
    KILL_GRACE,
    format_bash_result,
    run_bash_tool,
    run_shell,
    truncate,
)


def bash(cmd: str) -> BashCall:
    return BashCall(id="1", cmd=cmd)


@pytest.mark.parametrize(
    "cmd,stdout,stderr,returncode",
    [
        pytest.param(
            "echo out; echo err >&2; exit 3", "out\n", "err\n", 3, id="streams-apart"
        ),
        pytest.param(r"printf '\377'", "\ufffd", "", 0, id="invalid-utf8-replaced"),
    ],
)
async def test_run_bash_tool_keeps_streams_apart(
    cmd: str, stdout: str, stderr: str, returncode: int
) -> None:
    result = await run_bash_tool(bash(cmd), timeout=5)

    assert result == BashResult.completed(
        cmd, stdout=stdout, stderr=stderr, returncode=returncode
    )


async def test_run_bash_tool_times_out() -> None:
    start = time.monotonic()

    result = await run_bash_tool(bash("sleep 5"), timeout=0.1)

    assert result == BashResult.timeout("sleep 5")
    assert time.monotonic() - start < 1


async def test_run_bash_tool_timeout_keeps_partial_output() -> None:
    """Output printed before the kill is the best clue to why a command hung."""
    result = await run_bash_tool(bash("echo partial; sleep 5"), timeout=0.2)

    assert result.timed_out
    assert "partial" in result.stdout


async def test_run_bash_tool_timeout_holds_when_a_child_keeps_the_pipe_open() -> None:
    """A child outside the process group must not stretch the time limit."""
    start = time.monotonic()
    result = await run_bash_tool(bash("setsid sleep 3 & echo hi; sleep 3"), timeout=0.2)

    assert time.monotonic() - start < 0.2 + KILL_GRACE + 0.5
    assert result.timed_out
    assert "hi" in result.stdout


async def test_run_bash_tool_timeout_kills_child_processes(tmp_path: Path) -> None:
    """Killing only the shell would leave its children running unseen."""
    marker = tmp_path / "marker"

    await run_bash_tool(bash(f"(sleep 0.3; touch {marker}) & wait"), timeout=0.1)
    await asyncio.sleep(0.5)

    assert not marker.exists()


@pytest.mark.parametrize(
    "result,present,absent",
    [
        pytest.param(
            BashResult.completed("pwd", stdout="/repo", stderr="", returncode=0),
            ["pwd", "exit code 0", "stdout", "/repo", "stderr"],
            [],
            id="success",
        ),
        pytest.param(
            BashResult.completed(
                "ls nope", stdout="", stderr="no such file", returncode=2
            ),
            ["ls nope", "exit code 2", "stdout", "stderr", "no such file"],
            [],
            id="failure",
        ),
        pytest.param(
            BashResult.timeout("sleep 999", stdout="partial", stderr="oops"),
            ["sleep 999", "time limit", "partial", "oops"],
            ["exit code", "discarded"],
            id="timeout-keeps-output",
        ),
    ],
)
def test_format_bash_result(
    result: BashResult, present: list[str], absent: list[str]
) -> None:
    """Both streams are always labelled; a timeout keeps its partial output but has no exit code."""
    observation = format_bash_result(result)

    for part in present:
        assert part in observation
    for part in absent:
        assert part not in observation


@pytest.mark.parametrize(
    "text,limit,expected",
    [
        pytest.param("abc", 3, "abc", id="at-limit-unchanged"),
        pytest.param(
            "abcdef", 3, "abc\n[... truncated: showing 3 of 6 characters]", id="cut"
        ),
    ],
)
def test_truncate(text: str, limit: int, expected: str) -> None:
    assert truncate(text, limit=limit) == expected


def test_format_bash_result_truncates_each_stream() -> None:
    """The model's context is what we pay for, so long output is cut before it."""
    long = "x" * (MAX_OUTPUT_CHARS + 1)
    result = BashResult.completed("cat big", stdout=long, stderr=long, returncode=0)

    observation = format_bash_result(result)

    assert long not in observation
    assert observation.count("[... truncated") == 2


@pytest.mark.parametrize(
    "result,status",
    [
        pytest.param(
            BashResult.completed("true", stdout="", stderr="", returncode=0),
            "ok",
            id="exit-0",
        ),
        pytest.param(
            BashResult.completed("false", stdout="", stderr="", returncode=1),
            "failed",
            id="exit-1",
        ),
        pytest.param(BashResult.timeout("sleep 9"), "failed", id="timeout"),
    ],
)
def test_bash_result_status(result: BashResult, status: str) -> None:
    assert result.status == status


async def test_run_shell_is_run_bash_tool_without_the_wrapper() -> None:
    result = await run_shell("echo out; echo err >&2; exit 3", timeout=5)

    assert result == BashResult.completed(
        "echo out; echo err >&2; exit 3", stdout="out\n", stderr="err\n", returncode=3
    )


async def test_run_shell_times_out() -> None:
    result = await run_shell("sleep 5", timeout=0.1)

    assert result == BashResult.timeout("sleep 5")


async def test_run_shell_gives_the_command_no_stdin() -> None:
    # Point our own stdin at a pipe, so a child that inherited it would fail.
    read_end, write_end = os.pipe()
    saved = os.dup(0)
    os.dup2(read_end, 0)
    try:
        result = await run_shell("test /dev/stdin -ef /dev/null", timeout=5)
    finally:
        os.dup2(saved, 0)
        for fd in (saved, read_end, write_end):
            os.close(fd)

    assert result.returncode == 0


async def test_run_shell_starts_in_the_working_directory_the_prompt_names() -> None:
    result = await run_shell("pwd", timeout=5)
    assert Path(result.stdout.strip()).resolve() == Path.cwd().resolve()
