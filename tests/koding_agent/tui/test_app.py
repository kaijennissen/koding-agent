"""The Textual front end, driven by a fake model and fake tools through Textual's Pilot.

Fixture chain: `script` -> `llm` -> `app` -> `pilot`. A test changes what the
model says with `@pytest.mark.parametrize("script", [...])`; a class that needs
a special model overrides `llm`.
"""

import asyncio
import subprocess
from collections.abc import AsyncIterator, Callable
from pathlib import Path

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
)
from koding_agent.tui import app as tui_app
from koding_agent.tui.app import (
    NO_SELECTION,
    AgentApp,
    PromptArea,
    Status,
    ToolRow,
    describe,
)

MODEL = "some-model"
EXIT_HI = "<action><exit>hi</exit></action>"
BASH_TRUE = "<action><bash>true</bash></action>"

LS = BashCall(id="a", cmd="ls")
FAILED = BashResult.completed("ls", "", "boom", 1)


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


class TestGitBranch:
    @pytest.fixture
    def repo(self, tmp_path: Path) -> Path:
        subprocess.run(
            ["git", "init", "-q", "-b", "initial", str(tmp_path)], check=True
        )
        return tmp_path

    @staticmethod
    def set_branch(repo: Path, branch: str) -> None:
        subprocess.run(
            ["git", "-C", str(repo), "symbolic-ref", "HEAD", f"refs/heads/{branch}"],
            check=True,
        )

    async def test_reads_branch_and_omits_unavailable_cases(
        self, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        nested = repo / "nested"
        nested.mkdir()
        assert await tui_app.read_git_branch(nested) == "initial"
        assert await tui_app.read_git_branch(repo / "missing") is None

        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "-q",
                "--allow-empty",
                "-m",
                "initial",
            ],
            check=True,
        )
        subprocess.run(
            ["git", "-C", str(repo), "checkout", "-q", "--detach"], check=True
        )
        assert await tui_app.read_git_branch(repo) is None

        outside = tmp_path.parent / f"{tmp_path.name}-outside"
        outside.mkdir()
        assert await tui_app.read_git_branch(outside) is None
        monkeypatch.setenv("PATH", "")
        assert await tui_app.read_git_branch(repo) is None

    async def test_refreshes_at_start_and_end_of_run(self, repo: Path) -> None:
        release = asyncio.Event()
        calls = 0

        async def llm(_messages: list[Message]) -> LlmReply:
            nonlocal calls
            calls += 1
            if calls == 1:
                await release.wait()
                return LlmReply(
                    text="<action><bash>git symbolic-ref HEAD refs/heads/after</bash></action>"
                )
            return LlmReply(text=EXIT_HI)

        app = AgentApp(llm, model=MODEL, cwd=repo)
        async with app.run_test() as pilot:
            await settle(app, pilot)
            assert "⎇ initial" in status_line(app)
            self.set_branch(repo, "before")
            await pilot.press(*"go", "enter")
            await wait_until(pilot, lambda: "⎇ before" in status_line(app))
            assert app.busy
            release.set()
            await settle(app, pilot)
            assert "⎇ after" in status_line(app)
            assert not app.busy

    async def test_old_lookup_cannot_overwrite_newer_result(
        self, llm: LlmCall, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        release = asyncio.Event()
        started = asyncio.Event()
        calls = 0

        async def read_branch(_cwd: Path) -> str:
            nonlocal calls
            calls += 1
            if calls == 1:
                started.set()
                await release.wait()
                return "old"
            return "new"

        monkeypatch.setattr(tui_app, "read_git_branch", read_branch)
        app = AgentApp(llm, model=MODEL)
        async with app.run_test() as pilot:
            await started.wait()
            app.refresh_branch()
            await wait_until(pilot, lambda: "⎇ new" in status_line(app))
            release.set()
            await settle(app, pilot)
            assert "⎇ new" in status_line(app)
            assert "⎇ old" not in status_line(app)

    async def test_hides_previous_branch_when_git_disappears(
        self, repo: Path, llm: LlmCall, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app = AgentApp(llm, model=MODEL, cwd=repo)
        async with app.run_test() as pilot:
            await settle(app, pilot)
            assert "⎇ initial" in status_line(app)
            monkeypatch.setenv("PATH", "")
            app.refresh_branch()
            await settle(app, pilot)
            assert "⎇" not in status_line(app)

    async def test_new_session_refreshes_after_cancelling_a_tool(
        self, repo: Path
    ) -> None:
        command = "git symbolic-ref HEAD refs/heads/cancelled; touch changed; sleep 30"
        app = AgentApp(
            replies(f"<action><bash>{command}</bash></action>"),
            model=MODEL,
            cwd=repo,
        )
        async with app.run_test() as pilot:
            await settle(app, pilot)
            assert "⎇ initial" in status_line(app)
            await pilot.press(*"go", "enter")
            await wait_until(pilot, lambda: (repo / "changed").exists())
            await submit(app, pilot, "/new")
            assert "⎇ cancelled" in status_line(app)
            assert is_idle(app)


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
        await app.add_message("word " * 100, "assistant")
        await pilot.pause()
        label = app.query_one(".message.assistant .label")
        body = app.query_one(".message.assistant .body")
        assert body.region.height > 1
        assert body.region.x >= label.region.right

    async def test_the_newest_message_is_scrolled_fully_into_view(
        self, app: AgentApp, pilot: Pilot[None]
    ) -> None:
        for _ in range(5):
            await app.add_message("filler\n" * 5, "user")
        await app.add_message("last " * 60, "assistant")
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
        text = describe(LS, "failed", BashResult.completed("ls", "out\n", "boom", 1))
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
