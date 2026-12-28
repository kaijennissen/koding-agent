"""Textual front end: conversation on the left, tool calls on the right, prompt below.

The stylesheet names no colours, only theme variables (see `themes.py`), so the
dark and the light theme share it.

The app owns the conversation history and runs the core's `run_agent` as a
worker on Textual's event loop. The core reports progress through `on_event`;
`forward_event` turns each event into a Textual message, and the handlers
update the widgets.
"""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal, Protocol, assert_never

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.message import Message
from textual.reactive import reactive
from textual.widgets import Footer, ListItem, ListView, Static, TextArea
from textual.worker import WorkerCancelled

from koding_agent.banner import DEFAULT_LOGO_COLOURS, LogoColours, render_banner
from koding_agent.commands import canonical, parse_bang, parse_slash
from koding_agent.core import (
    DEFAULT_COMMAND_TIMEOUT,
    DEFAULT_MAX_TURNS,
    BashCall,
    BashResult,
    Context,
    Event,
    LlmCall,
    LlmError,
    OutOfTurns,
    SkillCall,
    SkillLibrary,
    SkillResult,
    ToolCall,
    ToolCancelled,
    ToolEnd,
    ToolResult,
    ToolStart,
    TurnStart,
    format_bash_result,
    initial_messages,
    run_agent,
    run_shell,
    truncate,
)
from koding_agent.core import (
    Message as ChatMessage,
)
from koding_agent.tui import DEFAULT_THEME
from koding_agent.tui.git_branch import read_git_branch
from koding_agent.tui.themes import THEMES

MAX_SHOWN_CHARS = 40_000  # local ! output: generous, but can't freeze the UI

type Status = Literal["running", "ok", "failed", "cancelled"]
type Role = Literal["user", "assistant", "error", "command", "shell"]

LABELS: dict[Role, str] = {
    "user": "you",
    "assistant": "agent",
    "error": "error",
    "command": "you $",  # the label carries the prompt sign; the body is the bare command
    "shell": "shell",
}
PIPS: dict[Status, str] = {"running": "□", "ok": "■", "failed": "■", "cancelled": "–"}


class MessageRow(Horizontal):
    """One message: the speaker's label in a gutter, the text beside it.

    Two widgets, so a wrapped or multi-line text stays indented under its first
    line instead of running back under the label. The role class (`user`,
    `assistant`, `error`, and for `!` commands `command` and `shell`) picks the
    colours; an error's label is a filled badge, so it differs from the user's
    without a new colour. The `command` label is lime text, and a lime badge on
    the light theme (see `AgentApp.CSS`).
    """

    DEFAULT_CSS = """
    MessageRow { height: auto; margin: 1 0 0 0; }
    MessageRow .label { width: auto; margin-right: 1; text-style: bold; }
    MessageRow .body { width: 1fr; }
    MessageRow.user .label { color: $secondary; }
    MessageRow.assistant .label { color: $primary; }
    MessageRow.error .label { color: $ink; background: $secondary; padding: 0 1; }
    MessageRow.error .body { color: $error; }
    MessageRow.command .label { color: $accent; }
    MessageRow.command .body { text-style: bold; }
    MessageRow.shell { margin: 0; }
    MessageRow.shell .label { color: $text-muted; }
    """

    def __init__(self, text: str, role: Role) -> None:
        super().__init__(classes=f"message {role}")
        self.text = text
        self.role: Role = role

    def compose(self) -> ComposeResult:
        yield Static(LABELS[self.role], classes="label", markup=False)
        yield Static(self.text, classes="body", markup=False)


class Shell(Protocol):
    """Runs a `!` command; `run_shell` in the app, a fake in tests."""

    def __call__(
        self, cmd: str, *, timeout: float, cwd: Path
    ) -> Awaitable[BashResult]: ...


def shell_output(result: BashResult) -> str:
    """What the user sees of a `!` command, finished or killed; capped."""
    if result.start_error is not None:
        return result.start_error
    parts = [result.stdout.rstrip("\n")] if result.stdout else []
    if result.stderr:
        parts.append(f"stderr: {result.stderr.rstrip()}")
    if result.returncode:
        parts.append(f"exit code: {result.returncode}")
    if not parts and not result.timed_out:
        parts.append(f"(no output, exit {result.returncode})")
    return truncate("\n".join(parts), limit=MAX_SHOWN_CHARS)


def shell_subtitle(cwd: Path, *, visible: bool) -> str:
    """The prompt's bottom border in shell mode: where it runs, who sees it."""
    try:
        where = f"~/{cwd.relative_to(Path.home())}"
    except ValueError:
        where = str(cwd)
    seen = (
        "the model sees the output" if visible else "local only, the model sees nothing"
    )
    return f"runs in {where} · {seen}"


def shell_message(result: BashResult) -> ChatMessage:
    """The history entry that shows the model a `!` command's result."""
    return {
        "role": "user",
        "content": "I ran this in the shell:\n"
        + format_bash_result(result),  # bounded, like the tool
    }


class ToolRow(ListItem):
    """One tool call: a status pip and the command on a single line.

    It is a ListItem, so the ToolPanel's ListView handles clicks and Up/Down.
    The status is a CSS class (`running`, `ok`, `failed`, `cancelled`) and also
    picks the pip: hollow while running, filled when done. The colours live in
    CSS and tests can assert on the class.
    """

    DEFAULT_CSS = """
    ToolRow { layout: horizontal; height: 1; }
    ToolRow .bullet { width: 2; color: $text-muted; }
    ToolRow .kind { width: auto; margin-right: 1; color: $text-muted; }
    ToolRow .cmd { width: 1fr; text-wrap: nowrap; text-overflow: ellipsis; }
    ToolRow.ok .bullet { color: $accent; }
    ToolRow.failed .bullet { color: $secondary; }
    """

    def __init__(self, tool: ToolCall) -> None:
        super().__init__(classes="running")
        self.tool = tool
        self.status: Status = "running"
        self.result: ToolResult | None = None  # set when the tool finishes

    def compose(self) -> ComposeResult:
        yield Static(PIPS[self.status], classes="bullet")
        yield Static(self.tool.kind.lower(), classes="kind", markup=False)
        yield Static(self.tool.subject, classes="cmd", markup=False)

    def on_mount(self) -> None:
        self.tooltip = self.tool.display  # hover shows the full command

    def set_status(self, status: Status) -> None:
        self.remove_class(self.status)
        self.add_class(status)
        self.status = status
        self.query_one(".bullet", Static).update(PIPS[status])


def describe(tool: ToolCall, status: Status, result: ToolResult | None) -> str:
    """The details text for one tool call: full command, outcome and output."""
    lines = [f"{tool.kind} · {status}"]
    match tool:
        case BashCall(cmd=cmd):
            lines.append(f"$ {cmd}")  # the real command, newlines kept
        case SkillCall(name=name):
            lines.append(f"skill: {name}")
    match result:
        case None:
            pass
        case BashResult(start_error=str() as error):
            lines.append(f"did not start: {error}")
        case BashResult(timed_out=True):
            lines.append("killed: hit the time limit")
        case BashResult(returncode=code, stdout=stdout, stderr=stderr):
            lines.append(f"exit code: {code}")
            if stdout:
                lines += ["", "── stdout ──", stdout.rstrip()]
            if stderr:
                lines += ["", "── stderr ──", stderr.rstrip()]
        case SkillResult(skill=skill, available=available):
            if skill is None:
                lines.append(f"unknown skill; available: {', '.join(available) or '-'}")
            else:
                lines.append(f"loaded from {skill.dir}")
    return "\n".join(lines)


NO_SELECTION = "Click a tool call, or press Ctrl+T and use ↑/↓."


class ToolPanel(Vertical):
    """Right-hand column: tool calls on top, details of the highlighted one below.

    Tab hides it; Ctrl+T focuses the list, Escape goes back to the prompt.
    """

    DEFAULT_CSS = """
    ToolPanel #tool-list { height: 1fr; background: transparent; }
    ToolPanel #details { height: 2fr; border-top: solid $rule; color: $text-muted; }
    """

    def compose(self) -> ComposeResult:
        yield ListView(id="tool-list", initial_index=None)
        with VerticalScroll(id="details"):
            yield Static(NO_SELECTION, id="tool-details", markup=False)

    def on_mount(self) -> None:
        self.border_title = "tools"

    async def add(self, row: ToolRow) -> None:
        await self.query_one("#tool-list", ListView).append(row)

    def show(self, row: ToolRow | None) -> None:
        text = describe(row.tool, row.status, row.result) if row else NO_SELECTION
        self.query_one("#tool-details", Static).update(Text(text))  # Text: no markup

    def refresh_row(self, row: ToolRow) -> None:
        """Called after a row changed; redraw the details if it is the shown one."""
        if row.highlighted:
            self.show(row)

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        self.show(event.item if isinstance(event.item, ToolRow) else None)


class StatusLine(Static):
    turn: reactive[int | None] = reactive(None)  # zero-based; None when idle
    branch: reactive[str | None] = reactive(None)

    def __init__(self, model: str, max_turns: int, think: str | None = None) -> None:
        super().__init__(id="status")
        self.model = model
        self.think = think
        self.max_turns = max_turns

    def on_mount(self) -> None:
        self.render_status()

    def watch_turn(self, turn: int | None) -> None:
        self.render_status()

    def watch_branch(self, branch: str | None) -> None:
        self.render_status()

    def render_status(self) -> None:
        if self.turn is None:
            state = Content.assemble(("□ ", "$text-muted"), ("ready", "bold"))
            count = "––"
        else:
            state = Content.assemble(("■ ", "$accent"), ("running", "bold"))
            count = f"{self.turn + 1:02d}"
        sep = ("  │  ", "$text-muted")
        think = ((f" ({self.think})", "$text-muted"),) if self.think else ()
        branch = ((f"  │  ⎇ {self.branch}", "$text-muted"),) if self.branch else ()
        self.update(
            Content.assemble(
                state,
                sep,
                f"turn {count} / {self.max_turns}",
                sep,
                self.model,
                *think,
                *branch,
            )
        )


class PromptArea(TextArea):
    """Multi-line prompt: Enter submits, Ctrl+J (or Shift+Enter) adds a newline.

    Shift+Enter only reaches us in terminals with an enhanced keyboard
    protocol; elsewhere it looks like Enter, so Ctrl+J is the dependable key.
    """

    BINDINGS = [
        Binding("enter", "submit", "Send", priority=True),
        Binding("ctrl+j,shift+enter", "newline", "Newline", priority=True),
    ]

    class Submitted(Message):
        def __init__(self, text: str) -> None:
            super().__init__()
            self.text = text

    def action_submit(self) -> None:
        self.post_message(self.Submitted(self.text))

    def action_newline(self) -> None:
        self.insert("\n")


class ToolStarted(Message):
    def __init__(self, tool: ToolCall) -> None:
        super().__init__()
        self.tool = tool


class ToolFinished(Message):
    def __init__(self, tool: ToolCall, result: ToolResult) -> None:
        super().__init__()
        self.tool = tool
        self.result = result


class ToolAborted(Message):
    def __init__(self, tool: ToolCall) -> None:
        super().__init__()
        self.tool = tool


class TurnStarted(Message):
    """The max turns are left out: the status line has them from the start."""

    def __init__(self, turn: int) -> None:
        super().__init__()
        self.turn = turn


class TurnFinished(Message):
    """Posted after a turn ends, so it is handled after that turn's other messages."""


class NewSession(Message):
    """Posted once the cancelled turn has finished, so the reset is handled last."""


class AgentApp(App[None]):
    """One conversation with the agent; at most one turn runs at a time.

    The model call and the skill library are passed in, so tests can use fakes.
    """

    # Each area keeps its brand colour as a border and a coloured title. While
    # the area has focus the title becomes a filled label, which marks focus.
    CSS = """
    #main { height: 1fr; }
    #conversation, #tools, #prompt { border-title-style: bold; }
    #conversation, #tools { background: $background; padding: 0 1; }
    #conversation { width: 1fr; border: solid $secondary; border-title-color: $secondary; }
    #tools {
        width: 30%; min-width: 32; max-width: 80;
        border: solid $primary; border-title-color: $primary;
    }
    #tools.collapsed { display: none; }
    #conversation:focus-within { border-title-color: $ink; border-title-background: $secondary; }
    #tools:focus-within { border-title-color: $ink; border-title-background: $primary; }
    #status { height: 1; padding: 0 1; background: $panel; color: $text-muted; }
    #prompt {
        height: auto; min-height: 3; max-height: 10;
        background: $prompt-background;
        border: solid $accent; border-title-color: $accent;
        border-subtitle-color: $text-muted;
    }
    #prompt:focus { border-title-color: $ink; border-title-background: $accent; }
    /* Here, not in MessageRow.DEFAULT_CSS: that one is scoped to the widget and
       cannot see the app's theme class. Lime text is unreadable on the light theme. */
    .-light-mode MessageRow.command .label { color: $ink; background: $accent; padding: 0 1; }
    ToolRow.-highlight { background: $panel; }
    ListView:focus > ToolRow.-highlight { background: $primary; color: $ink; }
    ListView:focus > ToolRow.-highlight .kind,
    ListView:focus > ToolRow.-highlight .cmd { color: $ink; }
    """

    BINDINGS = [
        Binding("tab", "toggle_tools", "Tools", priority=True),
        Binding("ctrl+t", "focus_tools", "Inspect", priority=True),
        Binding("ctrl+n", "new_session", "New", priority=True),
        Binding("escape", "focus_prompt", "Back", show=False),
        Binding("ctrl+c", "quit", "Exit", priority=True),
    ]

    def __init__(
        self,
        call: LlmCall,
        model: str,  # display only; the model actually called is baked into `call`
        think: str | None = None,  # display only, like `model`
        cwd: Path | None = None,
        skills: SkillLibrary = SkillLibrary({}),
        max_turns: int = DEFAULT_MAX_TURNS,
        command_timeout: float = DEFAULT_COMMAND_TIMEOUT,
        first_prompt: str | None = None,
        context: Context | None = None,
        theme: str = DEFAULT_THEME,
        logo_colours: LogoColours = DEFAULT_LOGO_COLOURS,
        shell: Shell = run_shell,
        branch_reader: Callable[[Path], str | None] = read_git_branch,
    ) -> None:
        super().__init__()
        self.install_themes(theme)
        self.context = context
        self.first_prompt = first_prompt
        self.call = call
        self.model = model
        self.think = think
        self.logo_colours: LogoColours = logo_colours
        self.max_turns = max_turns
        self.command_timeout = command_timeout
        self.shell = shell
        self.branch_reader = branch_reader
        self._branch_lookup_running = False
        self._branch_refresh_pending = False
        self.skills = skills
        self.cwd = cwd or Path.cwd()
        self.messages: list[ChatMessage] = self.fresh_history()
        self.busy = False
        self.rows: dict[str, ToolRow] = {}  # tool.id -> row

    def request_branch_refresh(self) -> None:
        # Coalesce requests while Git is running so a post-turn update is not lost.
        if self._branch_lookup_running:
            self._branch_refresh_pending = True
            return
        self._branch_lookup_running = True
        self.run_worker(self._update_branch, group="branch", exit_on_error=False)

    async def _update_branch(self) -> None:
        try:
            branch = await asyncio.to_thread(self.branch_reader, self.cwd)
        except Exception:
            branch = None
        pending = self._branch_refresh_pending
        self._branch_refresh_pending = False
        self._branch_lookup_running = False
        if pending:
            self.request_branch_refresh()
        else:
            self.query_one(StatusLine).branch = branch

    def fresh_history(self) -> list[ChatMessage]:
        return initial_messages(
            self.context,
            self.skills.catalog(),
            command_timeout=self.command_timeout,
            cwd=self.cwd,
        )

    def install_themes(self, name: str) -> None:
        """Offer only our themes: Textual's built-ins lack the variables the
        stylesheet uses, so picking one in the command palette would crash."""
        ours = {t.name for t in THEMES.values()}
        for builtin in self.available_themes.keys() - ours:
            self.unregister_theme(builtin)
        for theme in THEMES.values():
            self.register_theme(theme)
        self.theme = THEMES[name].name

    def compose(self) -> ComposeResult:
        with Horizontal(id="main"):
            conversation = VerticalScroll(id="conversation")
            conversation.border_title = "conversation"
            with conversation:
                yield Static(
                    Text.from_ansi(
                        render_banner(
                            self.model,
                            color=True,
                            context=self.context.path.name if self.context else None,
                            skills=self.skills.skills,
                            logo_colours=self.logo_colours,
                        ),
                        # a wrapped line would break the pixel logo apart
                        no_wrap=True,
                        overflow="ellipsis",
                    ),
                    id="banner",
                )
            yield ToolPanel(id="tools")
        yield StatusLine(self.model, self.max_turns, self.think)
        prompt = PromptArea(placeholder="Send a message", id="prompt", soft_wrap=True)
        prompt.border_title = "message"
        yield prompt
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#prompt", PromptArea).focus()
        self.request_branch_refresh()
        if self.first_prompt:  # goes through the normal submit path
            self.post_message(PromptArea.Submitted(self.first_prompt))

    def action_toggle_tools(self) -> None:
        self.query_one("#tools").toggle_class("collapsed")

    def action_focus_tools(self) -> None:
        """Show the panel and focus the list; start on the latest tool call."""
        self.query_one("#tools").remove_class("collapsed")
        tool_list = self.query_one("#tool-list", ListView)
        if tool_list.index is None and len(tool_list):
            tool_list.index = len(tool_list) - 1
        tool_list.focus()

    def action_focus_prompt(self) -> None:
        self.query_one("#prompt", PromptArea).focus()

    async def action_new_session(self) -> None:
        """Ctrl+N; unlike `/new`, the typed draft is kept."""
        await self.start_new_session()

    def forward_event(self, event: Event) -> None:
        """The core's OnEvent callback: translate to a message and return at once."""
        match event:
            case ToolStart(tool):
                self.post_message(ToolStarted(tool))
            case ToolEnd(tool, result):
                self.post_message(ToolFinished(tool, result))
            case ToolCancelled(tool):
                self.post_message(ToolAborted(tool))
            case TurnStart(turn, _):
                self.post_message(TurnStarted(turn))
            case _:
                assert_never(event)

    async def on_tool_started(self, message: ToolStarted) -> None:
        row = ToolRow(message.tool)
        self.rows[message.tool.id] = row
        await self.query_one("#tools", ToolPanel).add(row)

    def on_tool_finished(self, message: ToolFinished) -> None:
        # A missing id means an end without a start: a bug, so let it raise.
        row = self.rows[message.tool.id]
        row.result = message.result
        row.set_status(message.result.status)
        self.query_one("#tools", ToolPanel).refresh_row(row)

    def on_tool_aborted(self, message: ToolAborted) -> None:
        row = self.rows[message.tool.id]
        row.set_status("cancelled")
        self.query_one("#tools", ToolPanel).refresh_row(row)

    def on_turn_started(self, message: TurnStarted) -> None:
        self.query_one(StatusLine).turn = message.turn

    def on_turn_finished(self, message: TurnFinished) -> None:
        self.busy = False
        self.query_one(StatusLine).turn = None
        self.request_branch_refresh()

    async def add_message(self, text: str, *, role: Role) -> None:
        conversation = self.query_one("#conversation", VerticalScroll)
        await conversation.mount(MessageRow(text, role))
        conversation.scroll_end(animate=False)  # runs after the next refresh

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        """Label the prompt while typing: a leading `!` arms shell mode."""
        if event.text_area.id != "prompt":
            return
        prompt = self.query_one("#prompt", PromptArea)
        match parse_bang(event.text_area.text):
            case None:
                prompt.border_title, prompt.border_subtitle = "message", ""
            case (_, visible):
                prompt.border_title = "shell"
                prompt.border_subtitle = shell_subtitle(self.cwd, visible=visible)

    async def on_prompt_area_submitted(self, event: PromptArea.Submitted) -> None:
        text = event.text.strip()
        prompt = self.query_one("#prompt", PromptArea)
        if not text:
            prompt.clear()
            return
        # from the unstripped text: trailing whitespace can be shell syntax
        if (bang := parse_bang(event.text)) is not None:
            if self.busy:
                self.notify_busy()
                return
            cmd, visible = bang
            if not cmd.strip():
                self.notify("Nothing to run yet…", severity="warning")  # still typing
                return
            prompt.clear()
            self.busy = True  # a prompt sent now would miss the command's output
            self.run_worker(
                self.run_shell_escape(cmd, visible=visible),
                group="shell",
                exclusive=False,
            )
            return
        match parse_slash(text):
            case None:
                pass  # not a command: send it to the model
            case (name, _):
                prompt.clear()
                await self.run_command(name)
                return
        if self.busy:
            self.notify_busy()
            return
        prompt.clear()
        await self.add_message(text, role="user")
        self.messages.append({"role": "user", "content": text})
        self.busy = True
        self.run_worker(self.run_turn, exclusive=True, group="turn")

    def notify_busy(self) -> None:
        """Refuse a submit, keeping the typed text; say what we are waiting for."""
        shell = any(w.group == "shell" and w.is_running for w in self.workers)
        message = "A command is running…" if shell else "Agent is busy…"
        self.notify(message, severity="warning")

    async def run_shell_escape(self, cmd: str, *, visible: bool) -> None:
        """Run a user command and show its output; the model sees it iff `visible`.

        The app stays busy until the output is in the history, so no turn can
        start without it or have the history change under it.
        """
        local = "" if visible else "  (local only, not sent to the model)"
        await self.add_message(f"{cmd}{local}", role="command")
        try:
            result = await self.shell(cmd, timeout=self.command_timeout, cwd=self.cwd)
        except Exception as e:  # e.g. OSError: a deleted cwd; keep the app alive
            await self.add_message(
                f"Command `{cmd}` failed to start: {e}", role="error"
            )
        else:
            if shown := shell_output(result):  # (nearly) all of it, locally
                await self.add_message(shown, role="shell")
            if result.timed_out:  # it never finished: nothing to show the model
                await self.add_message(
                    f"Command `{cmd}` was killed after {self.command_timeout:g}s"
                    " (raise --command-timeout to allow longer commands).",
                    role="error",
                )
            elif visible:
                self.messages.append(shell_message(result))
        finally:
            self.busy = False

    async def run_command(self, name: str) -> None:
        """Run the slash command `name` (as typed; aliases are resolved here)."""
        match canonical(name):
            case "new":
                await self.start_new_session()
            case _:
                await self.add_message(f"Unknown command: /{name}", role="error")

    async def start_new_session(self) -> None:
        """Cancel the running turn or shell command, then post `NewSession`.

        Posting it last means the reset runs after the cancellation settles, so
        nothing from the old session can land in the new one.
        """
        for worker in [w for w in self.workers if w.group in ("turn", "shell")]:
            worker.cancel()
            with contextlib.suppress(WorkerCancelled):
                await worker.wait()
        self.post_message(NewSession())

    async def on_new_session(self, message: NewSession) -> None:
        await self.reset_session()

    async def reset_session(self) -> None:
        """Start over: fresh history, empty tool panel, banner only, not busy.

        Runs after the turn was cancelled, so it also clears what a turn that
        never got to post `TurnFinished` left behind.
        """
        self.messages = self.fresh_history()
        self.busy = False
        self.query_one(StatusLine).turn = None
        self.request_branch_refresh()
        self.rows.clear()
        await self.query_one("#tool-list", ListView).clear()
        self.query_one("#tools", ToolPanel).show(None)
        conversation = self.query_one("#conversation", VerticalScroll)
        await conversation.remove_children(".message")
        self.query_one("#prompt", PromptArea).focus()

    async def run_turn(self) -> None:
        """Worker body: run the agent on the history and show its answer or error."""
        try:
            answer, _ = await run_agent(
                messages=self.messages,
                max_turns=self.max_turns,
                call=self.call,
                skills=self.skills,
                on_event=self.forward_event,
                command_timeout=self.command_timeout,
                cwd=self.cwd,
            )
            await self.add_message(answer, role="assistant")
        except (LlmError, OutOfTurns) as e:
            # Keep the session: the history is still valid (LlmError appended
            # nothing; OutOfTurns kept the turns that ran), so the user can retry
            # or continue. Anything else is a bug and should crash loudly.
            await self.add_message(str(e), role="error")
        finally:
            self.post_message(TurnFinished())
