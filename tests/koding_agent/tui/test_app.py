"""The Textual front end, driven by a fake model and fake tools through Textual's Pilot.

Fixture chain: `script` -> `llm` -> `app` -> `pilot`. A test changes what the
model says with `@pytest.mark.parametrize("script", [...])`; a class that needs
a special model overrides `llm`.
"""

import asyncio
import subprocess
import threading
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from unittest.mock import Mock

import pytest
from textual.app import App, ComposeResult
from textual.containers import VerticalScroll
from textual.pilot import Pilot
from textual.widgets import Static

from fakes import ok, replies
from koding_agent.core import (
    BashCall,
    BashResult,
    Event,
    LlmCall,
    LlmError,
    LlmReply,
    Message,
    SkillCall,
    SkillResult,
    ToolCall,
    ToolCancelled,
    ToolEnd,
    ToolStart,
    TurnStart,
    format_bash_result,
    run_shell,
    truncate,
)
from koding_agent.tui.app import (
    MAX_SHOWN_CHARS,
    NO_SELECTION,
    AgentApp,
    PromptArea,
    Shell,
    Status,
    ToolRow,
    describe,
    read_git_branch,
    shell_message,
    shell_output,
    shell_subtitle,
)

MODEL = "some-model"
EXIT_HI = "<action><exit>hi</exit></action>"
BASH_TRUE = "<action><bash>true</bash></action>"

LS = BashCall(id="a", cmd="ls")
FAILED = BashResult.completed("ls", stdout="", stderr="boom", returncode=1)


# --- fixtures and helpers ------------------------------------------------


@pytest.fixture
def script() -> list[str | Exception]:
    return [EXIT_HI]


@pytest.fixture
def llm(script: list[str | Exception]) -> LlmCall:
    return replies(*script)


@pytest.fixture
def app(llm: LlmCall) -> AgentApp:
    return AgentApp(llm, model=MODEL, cwd=Path.cwd())


@pytest.fixture
async def pilot(app: AgentApp) -> AsyncIterator[Pilot[None]]:
    async with app.run_test() as pilot:
        yield pilot


async def settle(app: AgentApp, pilot: Pilot[None]) -> None:
    """Wait for the running turn, then let the messages it posted be handled."""
    await app.workers.wait_for_complete()  # pyright: ignore[reportUnknownMemberType]
    await pilot.pause()


async def submit(app: AgentApp, pilot: Pilot[None], text: str) -> None:
    await pilot.press(*text, "enter")
    await settle(app, pilot)


async def wait_until(
    pilot: Pilot[None], predicate: Callable[[], bool], timeout: float = 5.0
) -> None:
    """Let the app run until `predicate()` is true; fail the test on timeout."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() > deadline:
            pytest.fail(f"condition not met within {timeout}s")
        await pilot.pause(0.01)


def texts(app: App[None], selector: str) -> list[str]:
    return [str(w.render()) for w in app.query(selector)]


def said(app: AgentApp, role: str) -> list[str]:
    """The texts of the messages of one role, without their label."""
    return texts(app, f".message.{role} .body")


def status_line(app: AgentApp) -> str:
    return str(app.query_one("#status", Static).render())


def is_idle(app: AgentApp) -> bool:
    """The status line shows that no turn is running."""
    return "ready" in status_line(app)


def prompt_text(app: AgentApp) -> str:
    return app.query_one("#prompt", PromptArea).text


@pytest.fixture
def notes(app: AgentApp, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Collects the app's notifications (toasts) as plain messages."""
    seen: list[str] = []

    def notify(message: str, **_: object) -> None:
        seen.append(message)

    monkeypatch.setattr(app, "notify", notify)
    return seen


def tool_details(app: AgentApp) -> str:
    return str(app.query_one("#tool-details", Static).render())


def row_for(app: AgentApp, id: str) -> ToolRow:
    (row,) = [r for r in app.query(ToolRow) if r.tool.id == id]
    return row


# --- layout and prompt ---------------------------------------------------


class TestStatusLine:
    @pytest.mark.parametrize(
        ("think", "expected"),
        [
            pytest.param("high", " (high)", id="level"),
            pytest.param(None, "", id="none"),
        ],
    )
    async def test_shows_the_thinking_level_after_the_model(
        self, llm: LlmCall, think: str | None, expected: str
    ) -> None:
        app = AgentApp(llm, model=MODEL, think=think)
        async with app.run_test() as pilot:
            await pilot.pause()
            line = status_line(app)
        assert (MODEL + expected) in line


class TestLayout:
    async def test_banner_opens_the_conversation_and_prompt_has_focus(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        banner = app.query_one("#banner", Static)
        assert MODEL in str(banner.render())
        assert app.query_one("#conversation", VerticalScroll).children[0] is banner
        assert app.query_one("#prompt", PromptArea).has_focus

    @pytest.mark.parametrize(
        "screen_width,tools_width",
        [
            pytest.param(80, 32, id="narrow-uses-min"),
            pytest.param(200, 60, id="30-percent"),
            pytest.param(400, 80, id="wide-uses-max"),
        ],
    )
    async def test_tools_panel_scales_with_the_screen(
        self, app: AgentApp, screen_width: int, tools_width: int
    ) -> None:
        async with app.run_test(size=(screen_width, 30)):
            assert app.query_one("#tools").outer_size.width == tools_width

    async def test_tab_toggles_tools_panel(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        """Tab is a priority binding, so it wins over the focused TextArea."""
        tools = app.query_one("#tools")
        displayed: list[bool] = []
        for _ in range(2):
            await pilot.press("tab")
            displayed.append(tools.display)
        assert displayed == [False, True]


class TestMessages:
    @pytest.mark.parametrize(
        "script,role,label",
        [
            pytest.param([EXIT_HI], "user", "you", id="user"),
            pytest.param([EXIT_HI], "assistant", "agent", id="assistant"),
            pytest.param([LlmError("boom")], "error", "error", id="error"),
        ],
    )
    async def test_each_role_has_its_own_label(
        self, app: AgentApp, pilot: Pilot[None], role: str, label: str
    ) -> None:
        await submit(app, pilot, "yo")
        assert texts(app, f".message.{role} .label") == [label]

    async def test_a_long_message_stays_indented_under_its_first_line(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await app.add_message("word " * 100, role="assistant")
        await pilot.pause()
        label = app.query_one(".message.assistant .label")
        body = app.query_one(".message.assistant .body")
        assert body.region.height > 1
        assert body.region.x >= label.region.right

    async def test_the_newest_message_is_scrolled_fully_into_view(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        for _ in range(5):
            await app.add_message("filler\n" * 5, role="user")
        await app.add_message("last " * 60, role="assistant")
        await pilot.pause()
        conversation = app.query_one("#conversation", VerticalScroll)
        assert conversation.scroll_y == conversation.max_scroll_y
        last = conversation.children[-1]
        assert last.region.bottom <= conversation.content_region.bottom

    async def test_markup_in_a_message_is_shown_as_typed(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await submit(app, pilot, "[b]x[/b]")
        assert said(app, "user") == ["[b]x[/b]"]


class TestPrompt:
    @pytest.mark.parametrize(
        "keys,echo",
        [
            pytest.param([*"hello", "enter"], "hello", id="single-line"),
            pytest.param(["a", "ctrl+j", "b", "enter"], "a\nb", id="multi-line"),
        ],
    )
    async def test_enter_submits_the_whole_text_and_clears_the_prompt(
        self, app: AgentApp, pilot: Pilot[None], keys: list[str], echo: str
    ) -> None:
        await pilot.press(*keys)
        await settle(app, pilot)
        assert said(app, "user") == [echo]
        assert prompt_text(app) == ""

    @pytest.mark.parametrize(
        "keys,left_in_prompt",
        [
            pytest.param(["space", "enter"], "", id="blank-enter"),
            pytest.param(["a", "ctrl+j", "b"], "a\nb", id="ctrl+j-is-a-newline"),
        ],
    )
    async def test_does_not_submit(
        self, app: AgentApp, pilot: Pilot[None], keys: list[str], left_in_prompt: str
    ) -> None:
        await pilot.press(*keys)
        await settle(app, pilot)
        assert texts(app, ".message") == []
        assert prompt_text(app) == left_in_prompt


# --- tool rows -----------------------------------------------------------


class RowApp(App[None]):
    """Hosts a single ToolRow, to test the widget on its own."""

    def __init__(self, row: ToolRow) -> None:
        super().__init__()
        self.row = row

    def compose(self) -> ComposeResult:
        yield self.row


class TestToolRow:
    @pytest.fixture
    def cmd(self) -> str:
        return "ls"

    @pytest.fixture
    def tool(self, cmd: str) -> ToolCall:
        return BashCall(id="t1", cmd=cmd)

    @pytest.fixture
    async def row(self, tool: ToolCall) -> AsyncIterator[ToolRow]:
        app = RowApp(ToolRow(tool))
        async with app.run_test():
            yield app.row

    @staticmethod
    def status_classes(row: ToolRow) -> set[str]:
        return set(row.classes) & {"running", "ok", "failed", "cancelled"}

    @staticmethod
    def per_status[T](row: ToolRow, read: Callable[[], T]) -> dict[Status, T]:
        """`read()` once in each status, starting with the initial `running`."""
        seen: dict[Status, T] = {"running": read()}
        statuses: list[Status] = ["ok", "failed", "cancelled"]
        for status in statuses:
            row.set_status(status)
            seen[status] = read()
        return seen

    async def test_starts_running(self, row: ToolRow) -> None:
        assert self.status_classes(row) == {"running"}

    @pytest.mark.parametrize("status", ["ok", "failed", "cancelled"])
    async def test_set_status_replaces_the_css_class(
        self, row: ToolRow, status: Status
    ) -> None:
        """The colour lives in CSS, so exactly one status class may be set."""
        row.set_status(status)
        assert self.status_classes(row) == {status}

    async def test_pip_tells_running_done_and_cancelled_apart(
        self, row: ToolRow
    ) -> None:
        """Ok and failed share the done pip; their colour tells them apart."""
        bullet = row.query_one(".bullet", Static)
        pips = self.per_status(row, lambda: str(bullet.render()))
        assert pips["ok"] == pips["failed"]
        assert len({pips["running"], pips["ok"], pips["cancelled"]}) == 3

    async def test_finished_tools_are_coloured_and_the_rest_is_muted(
        self, row: ToolRow
    ) -> None:
        """A missing CSS rule would leave the class set but the colour unchanged."""
        bullet = row.query_one(".bullet")
        colours = self.per_status(row, lambda: bullet.styles.color)
        assert colours["running"] == colours["cancelled"]
        assert len({colours["running"], colours["ok"], colours["failed"]}) == 3

    @pytest.mark.parametrize(
        "cmd,shown",
        [
            pytest.param("echo a\necho b", "echo a echo b", id="one-line"),
            pytest.param("echo [b]hi[/b]", "echo [b]hi[/b]", id="no-markup"),
        ],
    )
    async def test_shows_the_command(self, row: ToolRow, shown: str) -> None:
        assert str(row.query_one(".cmd", Static).render()) == shown

    @pytest.mark.parametrize(
        "tool,kind,subject",
        [
            pytest.param(BashCall(id="t1", cmd="ls"), "bash", "ls", id="bash"),
            pytest.param(SkillCall(id="t1", name="pdf"), "skill", "pdf", id="skill"),
        ],
    )
    async def test_shows_kind_and_subject(
        self, row: ToolRow, kind: str, subject: str
    ) -> None:
        assert str(row.query_one(".kind", Static).render()) == kind
        assert str(row.query_one(".cmd", Static).render()) == subject

    async def test_tooltip_shows_the_full_command(self, row: ToolRow) -> None:
        assert row.tooltip == "Bash: ls"

    async def test_kind_is_muted(self, row: ToolRow) -> None:
        """The kind is secondary information: dimmer than the command, not bold."""
        kind, cmd = row.query_one(".kind"), row.query_one(".cmd")
        assert kind.styles.color != cmd.styles.color
        assert not kind.styles.text_style.bold


class TestDescribe:
    """The details text is a pure function, so it is tested without an app."""

    def test_running_bash_shows_the_full_multiline_command(self) -> None:
        text = describe(BashCall(id="a", cmd="echo a\necho b"), "running", None)
        assert text == "Bash · running\n$ echo a\necho b"

    def test_finished_bash_shows_exit_code_and_output(self) -> None:
        text = describe(
            LS,
            "failed",
            BashResult.completed("ls", stdout="out\n", stderr="boom", returncode=1),
        )
        assert "exit code: 1" in text
        assert "── stdout ──\nout" in text
        assert "── stderr ──\nboom" in text

    def test_timeout_is_reported(self) -> None:
        assert "time limit" in describe(LS, "failed", BashResult.timeout("ls"))

    def test_unknown_skill_lists_the_available_ones(self) -> None:
        result = SkillResult(name="x", skill=None, available=("pdf", "show-me"))
        text = describe(SkillCall(id="s", name="x"), "failed", result)
        assert "unknown skill; available: pdf, show-me" in text


class TestToolInspection:
    """Clicking or arrowing through the tool list shows the details below it."""

    async def start_two(self, app: AgentApp, pilot: Pilot[None]) -> None:
        app.forward_event(ToolStart(LS))
        app.forward_event(ToolEnd(LS, FAILED))
        app.forward_event(ToolStart(BashCall(id="b", cmd="pwd")))
        await pilot.pause()

    async def test_nothing_is_selected_at_first(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await self.start_two(app, pilot)
        assert tool_details(app) == NO_SELECTION

    async def test_click_shows_the_details(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await self.start_two(app, pilot)
        await pilot.click(row_for(app, "a"))
        await pilot.pause()
        assert "$ ls" in tool_details(app)
        assert "boom" in tool_details(app)

    async def test_ctrl_t_starts_on_the_latest_and_arrows_navigate(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await self.start_two(app, pilot)
        await pilot.press("ctrl+t")
        await pilot.pause()
        assert tool_details(app).startswith("Bash · running\n$ pwd")
        await pilot.press("up")
        await pilot.pause()
        assert "$ ls" in tool_details(app)

    async def test_escape_returns_to_the_prompt(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await self.start_two(app, pilot)
        await pilot.press("ctrl+t", "escape")
        assert app.query_one("#prompt", PromptArea).has_focus

    async def test_details_update_when_the_shown_tool_finishes(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await self.start_two(app, pilot)
        await pilot.press("ctrl+t")
        app.forward_event(ToolEnd(BashCall(id="b", cmd="pwd"), ok("pwd")))
        await pilot.pause()
        assert "exit code: 0" in tool_details(app)
        assert "pwd output" in tool_details(app)


class TestCoreEvents:
    """forward_event turns core events into rows and status text."""

    async def test_tool_start_mounts_a_running_row_in_the_tools_panel(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        app.forward_event(ToolStart(LS))
        await pilot.pause()
        (row,) = app.query_one("#tools").query(ToolRow)
        assert row.status == "running"
        assert row.tool == LS

    @pytest.mark.parametrize(
        "end,status",
        [
            pytest.param(ToolEnd(LS, ok("ls")), "ok", id="end-ok"),
            pytest.param(ToolEnd(LS, FAILED), "failed", id="end-failed"),
            pytest.param(ToolCancelled(LS), "cancelled", id="cancelled"),
        ],
    )
    async def test_end_event_sets_the_row_status(
        self, app: AgentApp, pilot: Pilot[None], end: Event, status: Status
    ) -> None:
        app.forward_event(ToolStart(LS))
        app.forward_event(end)
        await pilot.pause()
        assert row_for(app, "a").status == status

    async def test_parallel_tools_are_matched_by_id(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        b = BashCall(id="b", cmd="false")
        app.forward_event(ToolStart(LS))
        app.forward_event(ToolStart(b))
        app.forward_event(ToolEnd(b, FAILED))  # b finishes first
        await pilot.pause()
        assert (row_for(app, "a").status, row_for(app, "b").status) == (
            "running",
            "failed",
        )

    async def test_status_line_starts_idle_and_shows_the_model(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        assert is_idle(app)
        assert MODEL in status_line(app)

    async def test_turn_start_updates_the_status_line(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        app.forward_event(TurnStart(2, app.max_turns))  # zero-based
        await pilot.pause()
        line = status_line(app)
        assert "running" in line
        assert "3" in line
        assert MODEL in line


class TestBranchStatus:
    async def test_shows_branch_and_rereads_it_after_a_turn(self, llm: LlmCall) -> None:
        current = "main"

        def branch_reader(_: Path) -> str:
            return current

        app = AgentApp(llm, model=MODEL, branch_reader=branch_reader)
        async with app.run_test() as pilot:
            await wait_until(pilot, lambda: "⎇ main" in status_line(app))
            current = "feature"
            await submit(app, pilot, "go")
            await wait_until(pilot, lambda: "⎇ feature" in status_line(app))
            assert "⎇ main" not in status_line(app)

    async def test_omits_the_branch_segment_when_there_is_no_branch(
        self, llm: LlmCall
    ) -> None:
        app = AgentApp(llm, model=MODEL, branch_reader=lambda _: None)
        async with app.run_test() as pilot:
            await settle(app, pilot)
            assert "⎇" not in status_line(app)

    async def test_branch_lookup_does_not_block_the_prompt(self, llm: LlmCall) -> None:
        started = threading.Event()
        release = threading.Event()

        def branch_reader(_: Path) -> str:
            started.set()
            assert release.wait(timeout=5)
            return "main"

        app = AgentApp(llm, model=MODEL, branch_reader=branch_reader)
        async with app.run_test() as pilot:
            try:
                await wait_until(pilot, started.is_set)
                await pilot.press(*"responsive")
                assert prompt_text(app) == "responsive"
            finally:
                release.set()
            await wait_until(pilot, lambda: "⎇ main" in status_line(app))

    async def test_refresh_requested_during_a_lookup_is_not_lost(
        self, llm: LlmCall
    ) -> None:
        started = threading.Event()
        release = threading.Event()
        calls = 0

        def branch_reader(_: Path) -> str:
            nonlocal calls
            calls += 1
            if calls == 1:
                started.set()
                assert release.wait(timeout=5)
                return "main"
            return "feature"

        app = AgentApp(llm, model=MODEL, branch_reader=branch_reader)
        async with app.run_test() as pilot:
            try:
                await wait_until(pilot, started.is_set)
                app.request_branch_refresh()
            finally:
                release.set()
            await wait_until(pilot, lambda: "⎇ feature" in status_line(app))
            assert calls == 2


class TestGitBranch:
    def test_reads_the_current_branch(self, monkeypatch: pytest.MonkeyPatch) -> None:
        run = Mock(
            return_value=subprocess.CompletedProcess([], 0, stdout=" main\n", stderr="")
        )
        monkeypatch.setattr(subprocess, "run", run)
        assert read_git_branch(Path("/repo")) == "main"
        run.assert_called_once_with(
            ["git", "-C", "/repo", "branch", "--show-current"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )

    @pytest.mark.parametrize(("returncode", "stdout"), [(1, "main\n"), (0, "")])
    def test_omits_failed_or_empty_results(
        self, monkeypatch: pytest.MonkeyPatch, returncode: int, stdout: str
    ) -> None:
        run = Mock(
            return_value=subprocess.CompletedProcess(
                [], returncode, stdout=stdout, stderr=""
            )
        )
        monkeypatch.setattr(subprocess, "run", run)
        assert read_git_branch(Path("/repo")) is None

    @pytest.mark.parametrize(
        "error", [FileNotFoundError(), subprocess.TimeoutExpired("git", 2)]
    )
    def test_omits_git_errors(
        self, monkeypatch: pytest.MonkeyPatch, error: Exception
    ) -> None:
        monkeypatch.setattr(subprocess, "run", Mock(side_effect=error))
        assert read_git_branch(Path("/repo")) is None


# --- running turns -------------------------------------------------------


class TestTurn:
    """A submitted message runs the real run_agent with the fake model."""

    @pytest.mark.parametrize(
        "script,shown,roles",
        [
            pytest.param(
                [EXIT_HI],
                ("assistant", "hi"),
                ["system", "user", "assistant"],
                id="answer",
            ),
            pytest.param(
                [LlmError("boom")],
                ("error", "boom"),
                ["system", "user"],  # kept, so the user can retry
                id="llm-error",
            ),
        ],
    )
    async def test_outcome_is_shown_and_the_turn_cleaned_up(
        self,
        app: AgentApp,
        pilot: Pilot[None],
        shown: tuple[str, str],
        roles: list[str],
    ) -> None:
        await submit(app, pilot, "yo")
        role, text = shown
        assert said(app, role) == [text]
        assert [m["role"] for m in app.messages] == roles
        assert not app.busy
        assert is_idle(app)

    @pytest.mark.parametrize("script", [[BASH_TRUE, EXIT_HI]])
    async def test_tool_turn_leaves_a_finished_row(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await submit(app, pilot, "go")
        (row,) = app.query(ToolRow)
        assert row.status == "ok"
        assert said(app, "assistant") == ["hi"]

    @pytest.mark.parametrize("script", [[EXIT_HI, EXIT_HI]])
    async def test_next_turn_continues_the_history(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await submit(app, pilot, "a")
        await submit(app, pilot, "b")
        assert [m["content"] for m in app.messages[1:]] == ["a", EXIT_HI, "b", EXIT_HI]

    async def test_first_prompt_is_submitted_on_start(self) -> None:
        app = AgentApp(
            replies(EXIT_HI), model=MODEL, first_prompt="hello", cwd=Path.cwd()
        )
        async with app.run_test() as pilot:
            await settle(app, pilot)
            assert said(app, "user") == ["hello"]
            assert said(app, "assistant") == ["hi"]

    async def test_missing_working_directory_marks_tool_failed(
        self, tmp_path: Path
    ) -> None:
        cwd = tmp_path / "missing"
        app = AgentApp(replies(BASH_TRUE, EXIT_HI), model=MODEL, cwd=cwd)
        async with app.run_test() as pilot:
            await submit(app, pilot, "go")

            (row,) = app.query(ToolRow)
            text = describe(row.tool, row.status, row.result)
            assert row.status == "failed"
            assert "did not start" in text
            assert f"Working directory `{cwd}`" in text
            # the same directory reaches the prompt and the shell
            assert f"working directory, `{cwd}`" in app.messages[0]["content"]


class TestWhileBusy:
    """The model blocks until the test releases it, so the turn stays running."""

    @pytest.fixture
    def release(self) -> asyncio.Event:
        return asyncio.Event()

    @pytest.fixture
    def llm(self, release: asyncio.Event) -> LlmCall:
        async def blocked(_messages: list[Message]) -> LlmReply:
            await release.wait()
            return LlmReply(text=EXIT_HI)

        return blocked

    async def test_submit_keeps_the_text_and_starts_no_second_turn(
        self, app: AgentApp, pilot: Pilot[None], release: asyncio.Event
    ) -> None:
        await pilot.press(*"one", "enter")
        await pilot.press(*"two", "enter")
        await pilot.pause()
        assert app.busy
        assert prompt_text(app) == "two"
        assert said(app, "user") == ["one"]

        release.set()
        await settle(app, pilot)
        assert not app.busy
        assert said(app, "assistant") == ["hi"]

    async def test_bang_keeps_the_text_and_runs_nothing(
        self, app: AgentApp, pilot: Pilot[None], notes: list[str]
    ) -> None:
        await pilot.press(*"one", "enter")
        await pilot.press(*"!ls", "enter")
        await pilot.pause()

        assert prompt_text(app) == "!ls"
        assert notes == ["Agent is busy…"]
        assert said(app, "command") == []


class TestNewSession:
    @pytest.mark.parametrize("script", [[BASH_TRUE, EXIT_HI, EXIT_HI]])
    async def test_new_command_resets_the_session_without_asking_the_model(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        system_prompt = app.messages[0]
        await submit(app, pilot, "go")
        await pilot.press("ctrl+t", "escape")  # show a tool's details, back to prompt
        await pilot.pause()
        assert tool_details(app) != NO_SELECTION

        await submit(app, pilot, "/new")

        assert [m["role"] for m in app.messages] == ["system"]
        assert app.messages[0] == system_prompt
        assert not [m for m in app.messages if m["content"] == "/new"]
        assert not app.query(ToolRow)
        assert texts(app, ".message") == []
        assert app.query_one("#conversation", VerticalScroll).children[0] is (
            app.query_one("#banner", Static)
        )
        assert not app.busy
        assert is_idle(app)
        assert prompt_text(app) == ""
        assert tool_details(app) == NO_SELECTION

        await submit(app, pilot, "again")

        assert [m["content"] for m in app.messages[1:]] == ["again", EXIT_HI]

    @pytest.mark.parametrize(
        "script", [["<action><bash>sleep 30</bash></action>", EXIT_HI]]
    )
    async def test_new_command_while_a_tool_runs_cancels_the_turn(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await pilot.press(*"go", "enter")
        await wait_until(
            pilot, lambda: any(r.status == "running" for r in app.query(ToolRow))
        )

        await submit(app, pilot, "/new")

        assert [m["role"] for m in app.messages] == ["system"]
        assert not app.query(ToolRow)
        assert texts(app, ".message") == []
        assert not app.busy
        assert is_idle(app)

        await submit(app, pilot, "again")

        assert [m["content"] for m in app.messages[1:]] == ["again", EXIT_HI]
        assert said(app, "assistant") == ["hi"]

    @pytest.mark.parametrize("script", [[EXIT_HI, EXIT_HI]])
    async def test_new_command_right_after_a_submit_leaves_the_app_usable(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        """Both submits are queued before the turn's worker has started, e.g. pasted text."""
        app.post_message(PromptArea.Submitted("go"))
        app.post_message(PromptArea.Submitted("/new"))
        await settle(app, pilot)

        assert not app.busy
        assert is_idle(app)
        assert [m["role"] for m in app.messages] == ["system"]

        await submit(app, pilot, "again")

        assert [m["content"] for m in app.messages[-2:]] == ["again", EXIT_HI]

    async def test_ctrl_n_starts_a_new_session_and_keeps_the_draft(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await submit(app, pilot, "go")
        await pilot.press(*"draft")

        await pilot.press("ctrl+n")
        await settle(app, pilot)

        assert [m["role"] for m in app.messages] == ["system"]
        assert texts(app, ".message") == []
        assert prompt_text(app) == "draft"
        assert app.query_one("#prompt", PromptArea).has_focus

    @pytest.mark.parametrize(
        "script", [["<action><bash>sleep 30</bash></action>", EXIT_HI]]
    )
    async def test_ctrl_n_while_a_tool_runs_from_the_tool_list_cancels_the_turn(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await pilot.press(*"go", "enter")
        await wait_until(
            pilot, lambda: any(r.status == "running" for r in app.query(ToolRow))
        )

        await pilot.press("ctrl+t")  # focus the tool list
        await pilot.press("ctrl+n")
        await settle(app, pilot)

        assert [m["role"] for m in app.messages] == ["system"]
        assert not app.query(ToolRow)
        assert not app.busy
        assert app.query_one("#prompt", PromptArea).has_focus

        await submit(app, pilot, "again")

        assert [m["content"] for m in app.messages[1:]] == ["again", EXIT_HI]


class TestSlashCommands:
    async def test_unknown_command_shows_an_error_and_is_not_sent(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await submit(app, pilot, "/nope")

        assert said(app, "error") == ["Unknown command: /nope"]
        assert [m["role"] for m in app.messages] == ["system"]
        assert prompt_text(app) == ""

    async def test_a_path_is_sent_as_a_prompt(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await submit(app, pilot, "/etc/hosts is missing")

        assert app.messages[1]["content"] == "/etc/hosts is missing"
        assert said(app, "assistant") == ["hi"]

    async def test_clear_is_an_alias_for_new(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await submit(app, pilot, "go")

        await submit(app, pilot, "/clear")

        assert [m["role"] for m in app.messages] == ["system"]
        assert texts(app, ".message") == []


# --- shell escapes (! and !!) --------------------------------------------


async def broken(cmd: str, *, timeout: float, cwd: Path) -> BashResult:
    raise OSError("no such directory")


async def killed(cmd: str, *, timeout: float, cwd: Path) -> BashResult:
    return BashResult.timeout(cmd, stdout="partial\n")


@pytest.mark.parametrize(
    ("result", "shown"),
    [
        pytest.param(
            BashResult.completed("c", stdout="out\n", stderr="", returncode=0),
            "out",
            id="stdout",
        ),
        pytest.param(
            BashResult.completed("c", stdout="out\n", stderr="boom\n", returncode=2),
            "out\nstderr: boom\nexit code: 2",
            id="stderr-and-exit-code",
        ),
        pytest.param(
            BashResult.completed("c", stdout="", stderr="", returncode=0),
            "(no output, exit 0)",
            id="silent",
        ),
        pytest.param(
            BashResult.timeout("c", stdout="partial\n"), "partial", id="killed"
        ),
        pytest.param(BashResult.timeout("c"), "", id="killed-silent"),
        pytest.param(
            BashResult.failed_to_start("c", error="no such directory"),
            "no such directory",
            id="did-not-start",
        ),
    ],
)
def test_shell_output(result: BashResult, shown: str) -> None:
    assert shell_output(result) == shown


async def test_bang_runs_in_the_apps_working_directory(
    llm: LlmCall, tmp_path: Path
) -> None:
    seen: list[Path] = []

    async def spy(cmd: str, *, timeout: float, cwd: Path) -> BashResult:
        seen.append(cwd)
        return BashResult.completed(cmd, stdout="", stderr="", returncode=0)

    app = AgentApp(llm, model=MODEL, cwd=tmp_path, shell=spy)
    async with app.run_test() as pilot:
        await submit(app, pilot, "!ls")

    assert seen == [tmp_path]


def test_shell_subtitle_names_the_directory_and_who_sees_the_output(
    tmp_path: Path,
) -> None:
    repo = Path.home() / "work" / "repo"
    assert shell_subtitle(repo, visible=True) == (
        "runs in ~/work/repo · the model sees the output"
    )
    assert shell_subtitle(tmp_path, visible=False) == (
        f"runs in {tmp_path} · local only, the model sees nothing"
    )


@pytest.mark.parametrize(
    "result",
    [
        pytest.param(
            BashResult.completed("c", stdout="0" * 50_000, stderr="", returncode=0),
            id="finished",
        ),
        pytest.param(BashResult.timeout("c", stdout="0" * 50_000), id="killed"),
    ],
)
def test_shell_output_is_capped(result: BashResult) -> None:
    assert shell_output(result) == truncate("0" * 50_000, limit=MAX_SHOWN_CHARS)


def test_shell_message_is_what_the_bash_tool_would_report() -> None:
    result = BashResult.completed("c", stdout="0" * 50_000, stderr="", returncode=0)

    assert shell_message(result) == {
        "role": "user",
        "content": "I ran this in the shell:\n" + format_bash_result(result),
    }


class TestShellEscape:
    """`!cmd` runs a command and shows the model the output; `!!cmd` stays local.

    The fake shell records what it ran and blocks until the test releases it;
    a test swaps in another shell with `@pytest.mark.parametrize("shell", [...])`.
    """

    @pytest.fixture
    def ran(self) -> list[str]:
        return []

    @pytest.fixture
    def release(self) -> asyncio.Event:
        return asyncio.Event()

    @pytest.fixture
    def shell(self, ran: list[str], release: asyncio.Event) -> Shell:
        async def fake(cmd: str, *, timeout: float, cwd: Path) -> BashResult:
            ran.append(cmd)
            await release.wait()
            return BashResult.completed(cmd, stdout="out\n", stderr="", returncode=0)

        return fake

    @pytest.fixture
    def app(self, llm: LlmCall, shell: Shell) -> AgentApp:
        return AgentApp(llm, model=MODEL, shell=shell)

    @pytest.mark.parametrize("shell", [run_shell])
    @pytest.mark.parametrize(
        ("text", "echo", "seen_by_model"),
        [
            pytest.param("!echo out", "echo out", True, id="bang"),
            pytest.param(
                "!!echo out",
                "echo out  (local only, not sent to the model)",
                False,
                id="double-bang",
            ),
        ],
    )
    async def test_bang_echoes_the_command_above_its_output(
        self,
        app: AgentApp,
        pilot: Pilot[None],
        text: str,
        echo: str,
        seen_by_model: bool,
    ) -> None:
        before = list(app.messages)

        await submit(app, pilot, text)

        assert said(app, "command") == [echo]
        assert said(app, "shell") == ["out"]
        assert said(app, "assistant") == []  # not a model answer
        if seen_by_model:
            result = BashResult.completed(
                "echo out", stdout="out\n", stderr="", returncode=0
            )
            assert app.messages == [*before, shell_message(result)]
        else:
            assert app.messages == before

    async def test_bang_runs_the_command_with_its_trailing_whitespace(
        self,
        app: AgentApp,
        pilot: Pilot[None],
        ran: list[str],
        release: asyncio.Event,
    ) -> None:
        release.set()
        app.query_one("#prompt", PromptArea).load_text("!ls name\\ ")
        await pilot.press("enter")
        await settle(app, pilot)

        assert ran == ["ls name\\ "]

    @pytest.mark.parametrize("shell", [broken])
    async def test_bang_that_fails_to_start_shows_an_error(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await submit(app, pilot, "!ls")

        assert said(app, "error") == ["Command `ls` failed to start: no such directory"]
        assert not app.busy
        assert app.is_running

    @pytest.mark.parametrize("shell", [killed])
    async def test_bang_timeout_shows_the_partial_output_locally_only(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        before = list(app.messages)

        await submit(app, pilot, "!sleep 5")

        assert said(app, "shell") == ["partial"]
        [error] = said(app, "error")
        assert "killed" in error
        assert "--command-timeout" in error
        assert app.messages == before  # a killed command has nothing for the model

    async def test_bare_bang_is_a_no_op(
        self, app: AgentApp, pilot: Pilot[None], ran: list[str]
    ) -> None:
        await submit(app, pilot, "!")

        assert ran == []
        assert texts(app, ".message") == []
        assert prompt_text(app) == "!"  # still typing: keep it

    async def test_prompt_shows_shell_mode_while_typing(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        prompt = app.query_one("#prompt", PromptArea)

        await pilot.press("!", "l", "s")
        assert prompt.border_title == "shell"
        assert "the model sees the output" in str(prompt.border_subtitle)

        await pilot.press("home", "!")  # `!!ls`: same border, other subtitle
        assert prompt.border_title == "shell"
        assert "local only" in str(prompt.border_subtitle)

        prompt.clear()
        await pilot.pause()
        assert prompt.border_title == "message"
        assert not prompt.border_subtitle

    async def test_prompt_while_a_command_runs_waits_and_says_so(
        self,
        app: AgentApp,
        pilot: Pilot[None],
        release: asyncio.Event,
        notes: list[str],
    ) -> None:
        before = len(app.messages)
        await pilot.press(*"!ls", "enter")
        await pilot.press(*"hi", "enter")
        await pilot.pause()
        assert app.busy
        assert prompt_text(app) == "hi"  # refused, kept for later
        assert notes == ["A command is running…"]

        release.set()
        await settle(app, pilot)
        assert not app.busy
        assert len(app.messages) == before + 1  # only the command's output
        assert said(app, "user") == []

    async def test_ctrl_n_cancels_a_running_command(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        await pilot.press(*"!ls", "enter")
        await pilot.pause()
        assert app.busy

        await pilot.press("ctrl+n")  # the shell is never released
        await settle(app, pilot)

        assert [m["role"] for m in app.messages] == ["system"]
        assert texts(app, ".message") == []
        assert not app.busy
