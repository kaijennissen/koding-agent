"""Running bash commands, and the observation text the model reads about them."""

import asyncio
import contextlib
import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from koding_agent.core import BashResult
from koding_agent.core.limits import MAX_OUTPUT_CHARS
from koding_agent.core.tools.bash import (
    KILL_GRACE,
    format_bash_result,
    run_shell,
    truncate,
)


@pytest.mark.parametrize(
    "cmd,stdout,stderr,returncode",
    [
        pytest.param(
            "echo out; echo err >&2; exit 3", "out\n", "err\n", 3, id="streams-apart"
        ),
        pytest.param(r"printf '\377'", "\ufffd", "", 0, id="invalid-utf8-replaced"),
    ],
)
async def test_run_shell_keeps_streams_apart(
    cmd: str, stdout: str, stderr: str, returncode: int
) -> None:
    result = await run_shell(cmd, timeout=5, cwd=Path.cwd())

    assert result == BashResult.completed(
        cmd, stdout=stdout, stderr=stderr, returncode=returncode
    )


async def test_run_shell_times_out() -> None:
    start = time.monotonic()

    result = await run_shell("sleep 5", timeout=0.1, cwd=Path.cwd())

    assert result == BashResult.timeout("sleep 5")
    assert time.monotonic() - start < 1


async def test_run_shell_timeout_keeps_partial_output() -> None:
    """Output printed before the kill is the best clue to why a command hung."""
    result = await run_shell("echo partial; sleep 5", timeout=0.2, cwd=Path.cwd())

    assert result.timed_out
    assert "partial" in result.stdout


async def test_run_shell_timeout_holds_when_a_child_keeps_the_pipe_open() -> None:
    """A child outside the process group must not stretch the time limit."""
    start = time.monotonic()
    result = await run_shell(
        "setsid sleep 3 & echo hi; sleep 3", timeout=0.2, cwd=Path.cwd()
    )

    assert time.monotonic() - start < 0.2 + KILL_GRACE + 0.5
    assert result.timed_out
    assert "hi" in result.stdout


async def test_run_shell_timeout_kills_child_processes(tmp_path: Path) -> None:
    """Killing only the shell would leave its children running unseen."""
    marker = tmp_path / "marker"

    await run_shell(f"(sleep 0.3; touch {marker}) & wait", timeout=0.1, cwd=Path.cwd())
    await asyncio.sleep(0.5)

    assert not marker.exists()


async def test_run_shell_uses_requested_working_directory(
    tmp_path: Path,
) -> None:
    result = await run_shell("pwd", timeout=5, cwd=tmp_path)

    assert Path(result.stdout.strip()).resolve() == tmp_path.resolve()


async def test_run_shell_reports_non_directory_cwd(tmp_path: Path) -> None:
    cwd = tmp_path / "file"
    cwd.touch()

    result = await run_shell("pwd", timeout=5, cwd=cwd)

    assert result.status == "failed"
    assert f"Working directory `{cwd}` does not exist or is not a directory" in (
        format_bash_result(result)
    )
    assert "did not start" in format_bash_result(result)


async def test_run_shell_does_not_hide_unrelated_launch_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def missing_shell(
        *args: object, **kwargs: object
    ) -> asyncio.subprocess.Process:
        raise FileNotFoundError("missing shell")

    monkeypatch.setattr(asyncio, "create_subprocess_shell", missing_shell)
    with pytest.raises(FileNotFoundError, match="missing shell"):
        await run_shell("pwd", timeout=5, cwd=tmp_path)


async def test_run_shell_cancel_kills_child_processes(tmp_path: Path) -> None:
    """Cancelling (a new session in the TUI) must not leave the command running."""
    marker = tmp_path / "marker"
    task = asyncio.create_task(
        run_shell(f"sleep 0.3; touch {marker}", timeout=5, cwd=Path.cwd())
    )
    await asyncio.sleep(0.1)

    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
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


@pytest.fixture
def open_stdin_pipe() -> Iterator[None]:
    """Point our own stdin at a pipe, so a child that inherited it would see it.

    Pytest already puts /dev/null on fd 0, so without this the test below
    would pass even if the command inherited our stdin.
    """
    read_end, write_end = os.pipe()
    saved = os.dup(0)
    os.dup2(read_end, 0)
    yield
    os.dup2(saved, 0)
    for fd in (saved, read_end, write_end):
        os.close(fd)


@pytest.mark.usefixtures("open_stdin_pipe")
async def test_run_shell_gives_the_command_no_stdin() -> None:
    result = await run_shell("test /dev/stdin -ef /dev/null", timeout=5, cwd=Path.cwd())

    assert result.returncode == 0
