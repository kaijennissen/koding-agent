"""The Bash tool: run a shell command under a wall-clock limit."""

import asyncio
import os
import signal
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Literal, Self

from koding_agent.core.limits import MAX_OUTPUT_CHARS

KILL_GRACE = 1.0  # seconds to collect output after the kill


@dataclass(frozen=True)
class BashResult:
    cmd: str
    stdout: str
    stderr: str
    returncode: int | None
    timed_out: bool
    start_error: str | None = None

    @classmethod
    def completed(
        cls, cmd: str, *, stdout: str, stderr: str, returncode: int | None
    ) -> Self:
        return cls(
            cmd, stdout=stdout, stderr=stderr, returncode=returncode, timed_out=False
        )

    @classmethod
    def timeout(cls, cmd: str, *, stdout: str = "", stderr: str = "") -> Self:
        return cls(cmd, stdout=stdout, stderr=stderr, returncode=None, timed_out=True)

    @classmethod
    def failed_to_start(cls, cmd: str, *, error: str) -> Self:
        return cls(
            cmd,
            stdout="",
            stderr="",
            returncode=None,
            timed_out=False,
            start_error=error,
        )

    @property
    def status(self) -> Literal["ok", "failed"]:
        if self.timed_out or self.returncode != 0:
            return "failed"
        return "ok"


@dataclass(frozen=True, kw_only=True)
class BashCall:
    kind: ClassVar[str] = "Bash"
    id: str
    cmd: str

    @property
    def subject(self) -> str:
        return self.cmd.replace("\n", " ")

    @property
    def display(self) -> str:
        return f"{self.kind}: {self.subject}"


def format_bash_result(result: BashResult) -> str:
    """Turn a BashResult into the text the model reads."""
    if result.start_error is not None:
        return f"Command `{result.cmd}` did not start: {result.start_error}"
    if result.timed_out:
        return (
            f"Command `{result.cmd}` was killed because it hit the time limit. "
            "It did not finish, so its result and side effects are unknown.\n"
            "Output before it was killed:\n"
            f'stdout: "{truncate(result.stdout)}"\n'
            f'stderr: "{truncate(result.stderr)}"'
        )
    return (
        f"Command `{result.cmd}` finished with exit code {result.returncode}.\n"
        f'stdout: "{truncate(result.stdout)}"\n'
        f'stderr: "{truncate(result.stderr)}"'
    )


def truncate(text: str, *, limit: int = MAX_OUTPUT_CHARS) -> str:
    """Keep the first `limit` characters and say how much was cut."""
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[... truncated: showing {limit} of {len(text)} characters]"


async def run_shell(cmd: str, *, timeout: float, cwd: Path) -> BashResult:
    """Run a shell command under a wall-clock limit; no tool machinery."""
    try:
        proc = await asyncio.create_subprocess_shell(
            cmd,
            cwd=cwd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
    except (
        FileNotFoundError,
        NotADirectoryError,
    ):
        if cwd.is_dir():
            raise
        return BashResult.failed_to_start(
            cmd,
            error=f"Working directory `{cwd}` does not exist or is not a directory. "
            "Restore it or restart the agent in an existing directory.",
        )
    proc_id = proc.pid

    stdout = bytearray()
    stderr = bytearray()
    readers = [
        asyncio.create_task(_drain(proc.stdout, stdout)),
        asyncio.create_task(_drain(proc.stderr, stderr)),
    ]
    timed_out = False

    try:
        await asyncio.wait_for(proc.wait(), timeout=timeout)
    except TimeoutError:
        timed_out = True
    finally:
        try:
            os.killpg(proc_id, signal.SIGKILL)
        except ProcessLookupError:
            pass
        # A child that left the process group (setsid, a daemon) can keep the
        # pipes open; collect what arrived, but never wait for it to exit.
        _, pending = await asyncio.wait(
            [*readers, asyncio.ensure_future(proc.wait())], timeout=KILL_GRACE
        )
        for task in pending:
            task.cancel()

    out = stdout.decode(errors="replace")
    err = stderr.decode(errors="replace")
    if timed_out:
        return BashResult.timeout(cmd, stdout=out, stderr=err)
    return BashResult.completed(cmd, stdout=out, stderr=err, returncode=proc.returncode)


async def run_bash_tool(tool: BashCall, *, timeout: float, cwd: Path) -> BashResult:
    """Run a Bash tool call: the same shell machinery, wrapped in a tool call."""
    return await run_shell(tool.cmd, timeout=timeout, cwd=cwd)


async def _drain(stream: asyncio.StreamReader | None, buffer: bytearray) -> None:
    """Append everything `stream` yields to `buffer` until EOF."""
    if stream is None:
        return
    while chunk := await stream.read(65536):
        buffer.extend(chunk)
