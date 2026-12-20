"""Design drafts for the TUI, aligned with the website draft in PR #118.

Each draft is an `AgentApp` subclass with a theme and some CSS (and, for a few,
small widget changes). The script fills each draft with a scripted session and
saves an SVG screenshot. Nothing is executed: tool calls are posted as finished
events with canned results, and the fake model only ever answers with <exit>.

    uv run python scripts/tui_drafts.py                # all drafts -> ./tui-drafts/*.svg
    uv run python scripts/tui_drafts.py --out /tmp/x   # somewhere else
    uv run python scripts/tui_drafts.py --live chapter # open one draft in the terminal
"""

import argparse
import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import ClassVar

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Container, Horizontal, VerticalScroll
from textual.theme import Theme
from textual.widgets import Footer, Static

from koding_agent.banner import render_banner
from koding_agent.core import (
    BashCall,
    BashResult,
    LlmReply,
    Message,
    ToolCall,
)
from koding_agent.tui.app import (
    AgentApp,
    PromptArea,
    Status,
    ToolFinished,
    ToolPanel,
    ToolRow,
    ToolStarted,
    TurnFinished,
    TurnStarted,
)

# The banner's brand colours (banner.py) and the website's paper/ink palette.
MAGENTA, BLUE, LIME = "#FF00D4", "#006FFF", "#A9FF17"
INK, INK_2, INK_RULE, INK_MUTED, INK_TEXT = (
    "#11130F",
    "#1B1E18",
    "#45483F",
    "#7D8177",
    "#E3E2DC",
)
PAPER, PAPER_2, PAPER_3, PAPER_RULE, PAPER_MUTED = (
    "#E7E3D8",
    "#DEDAD0",
    "#D4D0C5",
    "#A6A197",
    "#69665F",
)

INK_THEME = Theme(
    name="koding-ink",
    primary=BLUE,
    secondary=MAGENTA,
    accent=LIME,
    success=LIME,
    warning="#FFD400",
    error=MAGENTA,
    foreground=INK_TEXT,
    background=INK,
    surface=INK_2,
    panel=INK_2,
    boost="#22251E",
    dark=True,
    variables={
        "footer-background": INK,
        "footer-key-foreground": LIME,
        "footer-description-foreground": INK_MUTED,
        "block-cursor-background": LIME,
        "block-cursor-foreground": INK,
        "block-cursor-text-style": "none",
        "input-selection-background": f"{BLUE} 40%",
        "scrollbar": INK_RULE,
        "scrollbar-hover": INK_MUTED,
        "scrollbar-active": LIME,
        "scrollbar-background": INK,
    },
)

PAPER_THEME = Theme(
    name="koding-paper",
    primary=BLUE,
    secondary=MAGENTA,
    accent=LIME,
    success="#3E7A00",  # lime is unreadable as text on paper; keep it for fills
    warning="#B36B00",
    error=MAGENTA,
    foreground=INK,
    background=PAPER,
    surface=PAPER_2,
    panel=PAPER_3,
    boost=PAPER_3,
    dark=False,
    variables={
        "footer-background": PAPER_3,
        "footer-key-foreground": INK,
        "footer-key-background": LIME,
        "footer-description-foreground": PAPER_MUTED,
        "block-cursor-background": LIME,
        "block-cursor-foreground": INK,
        "block-cursor-text-style": "none",
        "input-selection-background": f"{BLUE} 30%",
        "scrollbar": PAPER_RULE,
        "scrollbar-hover": PAPER_MUTED,
        "scrollbar-active": MAGENTA,
        "scrollbar-background": PAPER_2,
    },
)


async def exit_only(_messages: list[Message]) -> LlmReply:
    """The fake model: always answers at once, so no tool ever runs."""
    return LlmReply(text="<action><exit>(draft: no model attached)</exit></action>")


# --- building blocks shared by the drafts ----------------------------------


class SquareRow(ToolRow):
    """Tool row like the website's: a square status pip, lowercase kind."""

    def compose(self) -> ComposeResult:
        yield Static("■", classes="bullet")
        yield Static(f"⌁ {self.tool.kind.lower()}", classes="kind", markup=False)
        yield Static(self.tool.subject, classes="cmd", markup=False)


class InlineTool(Static):
    """A tool call echoed into the conversation, like the boxed rows in the hero."""

    def __init__(self, tool: ToolCall) -> None:
        super().__init__(classes="inline-tool running")
        self.tool = tool

    def on_mount(self) -> None:
        self.render_row("running")

    def render_row(self, status: str) -> None:
        self.set_classes(f"inline-tool {status}")
        pip = {"running": "◌", "ok": "✓", "failed": "✗", "cancelled": "–"}[status]
        text = Text()
        text.append(f"{pip} ", style="bold")
        text.append(f"⌁ {self.tool.kind.lower()}  ", style="italic")
        text.append(self.tool.subject)
        self.update(text)


class Draft(AgentApp):
    """Base for the drafts: knobs for titles, prefixes, rows and the status line."""

    SUMMARY: ClassVar[str] = ""
    THEME: ClassVar[Theme | None] = None
    TITLES: ClassVar[tuple[str, str, str]] = ("Conversation", "Tools", "Message")
    ROW: ClassVar[type[ToolRow]] = ToolRow
    PREFIXES: ClassVar[dict[str, tuple[str, str]] | None] = (
        None  # role -> (text, style)
    )
    STATUS: ClassVar[bool] = False  # segmented status line instead of "Working…"
    INLINE_TOOLS: ClassVar[bool] = False

    def __init__(self) -> None:
        super().__init__(exit_only, model="qwen3-coder:30b", max_turns=10)

    def on_mount(self) -> None:
        if self.THEME:
            self.register_theme(self.THEME)
            self.theme = self.THEME.name
        conv, tools, prompt = self.TITLES
        self.query_one("#conversation").border_title = conv
        self.query_one("#tools").border_title = tools
        self.query_one("#prompt").border_title = prompt
        # AgentApp.on_mount runs after this one: Textual calls the handler of
        # every class in the MRO unless a handler calls prevent_default().

    async def add_message(self, text: str, role: str) -> None:
        if self.PREFIXES is None or role not in self.PREFIXES:
            await super().add_message(text, role)
            return
        label, style = self.PREFIXES[role]
        body = text.removeprefix("> ") if role == "user" else text
        rich = Text.assemble((label, style), body)
        conversation = self.query_one("#conversation", VerticalScroll)
        await conversation.mount(Static(rich, classes=f"message {role}"))
        conversation.scroll_end(animate=False)

    async def on_tool_started(self, message: ToolStarted) -> None:
        message.prevent_default()  # replaces AgentApp's handler
        row = self.ROW(message.tool)
        self.rows[message.tool.id] = row
        await self.query_one("#tools", ToolPanel).add(row)
        if self.INLINE_TOOLS:
            inline = InlineTool(message.tool)
            inline.id = f"inline-{message.tool.id}"
            conversation = self.query_one("#conversation", VerticalScroll)
            await conversation.mount(inline)

    def on_tool_finished(self, message: ToolFinished) -> None:
        message.prevent_default()
        super().on_tool_finished(message)
        if self.INLINE_TOOLS:
            inline = self.query_one(f"#inline-{message.tool.id}", InlineTool)
            inline.render_row(message.result.status)

    def on_turn_started(self, message: TurnStarted) -> None:
        message.prevent_default()
        if not self.STATUS:
            super().on_turn_started(message)
            return
        status = Text()
        status.append("■ ", style=LIME)
        status.append("running", style="bold")
        segments = [
            f"turn {message.turn + 1:02d} / {message.max_turns}",
            f"tools {len(self.rows)}",
            f"model {self.model}",
        ]
        for segment in segments:
            status.append("  │  ", style=INK_MUTED)
            status.append(segment)
        self.query_one("#status", Static).update(status)


# --- the drafts --------------------------------------------------------------


class Current(Draft):
    SUMMARY = "today's TUI, for comparison"


SHARP_CSS = f"""
#conversation {{ border: solid {MAGENTA}; border-title-color: {MAGENTA}; }}
#tools {{ border: solid {BLUE}; border-title-color: {BLUE}; }}
ToolPanel #details {{ border-top: solid {INK_RULE}; }}
#prompt {{ border: solid {INK_RULE}; border-title-color: {INK_MUTED}; }}
#prompt:focus {{ border: solid {LIME}; border-title-color: {LIME}; }}
.message.user {{ background: {INK_2}; }}
ToolRow.running .bullet {{ color: $warning; }}
"""


class Sharp(Draft):
    SUMMARY = "smallest step: brand theme + square borders, one colour per panel"
    THEME = INK_THEME
    TITLES = ("conversation", "tools", "message")
    CSS = AgentApp.CSS + SHARP_CSS


CHAPTER_CSS = f"""
Screen {{ background: {INK}; }}
#conversation, #tools {{
    border: solid {INK_RULE};
    border-title-color: {INK_MUTED};
    border-title-style: none;
}}
#conversation:focus-within {{ border: solid {MAGENTA}; border-title-color: {MAGENTA}; }}
#tools:focus-within {{ border: solid {BLUE}; border-title-color: {BLUE}; }}
#prompt {{ border: solid {INK_RULE}; border-title-color: {INK_MUTED}; background: {INK}; }}
#prompt:focus {{ border: solid {LIME}; border-title-color: {LIME}; }}
ToolPanel #details {{ border-top: solid {INK_RULE}; color: {INK_MUTED}; }}
ToolRow .kind {{ color: {INK_MUTED}; text-style: none; }}
ToolRow.running .bullet {{ color: $warning; }}
ToolRow.ok .bullet {{ color: {LIME}; }}
ToolRow.failed .bullet {{ color: {MAGENTA}; }}
ToolRow.-highlight {{ background: {INK_2}; }}
ListView:focus > ToolRow.-highlight {{ background: {LIME}; color: {INK}; }}
ListView:focus > ToolRow.-highlight .kind,
ListView:focus > ToolRow.-highlight .cmd {{ color: {INK}; }}
.message.user {{ background: transparent; padding: 0; }}
.message.assistant {{ color: {INK_TEXT}; }}
#status {{ color: {INK_MUTED}; border-top: solid {INK_RULE}; height: 2; }}
"""

CHAPTER_PREFIXES = {
    "user": ("you › ", f"bold {MAGENTA}"),
    "assistant": ("agent › ", f"bold {BLUE}"),
    "error": ("! ", f"bold {MAGENTA}"),
}


class Chapter(Draft):
    SUMMARY = (
        "mirrors the hero terminal: numbered chapters, you ›/agent ›, status strip"
    )
    THEME = INK_THEME
    TITLES = ("01 / conversation", "02 / tools", "03 / message")
    ROW = SquareRow
    PREFIXES = CHAPTER_PREFIXES
    STATUS = True
    CSS = AgentApp.CSS + CHAPTER_CSS


SHADOW_CSS = f"""
/* Each panel sits in a .frame; two shadow widgets on lower layers peek out
   1 and 2 cells to the right and below, drawn with half-block "inner" borders. */
.frame {{ layers: s2 s1 front; height: 1fr; }}
.frame > .shadow {{ width: 1fr; height: 1fr; }}
.frame > .s1 {{ layer: s1; margin: 1 1 1 1; }}
.frame > .s2 {{ layer: s2; margin: 2 0 0 2; }}
.frame > .body {{ layer: front; margin: 0 2 2 0; }}
.frame:focus-within > .s1 {{ border-right: inner {BLUE}; border-bottom: inner {BLUE}; }}
.frame:focus-within > .s2 {{ border-right: inner {MAGENTA}; border-bottom: inner {MAGENTA}; }}
#conv-frame {{ width: 1fr; }}
#tools-frame {{ width: 30%; min-width: 34; max-width: 82; }}
#prompt-frame {{ height: auto; max-height: 12; }}
#prompt-frame > .shadow {{ height: 100%; }}
#conversation {{ width: 1fr; height: 1fr; }}
#tools {{ width: 1fr; height: 1fr; max-width: 100%; min-width: 0; }}
#prompt {{ height: auto; }}
#status {{ border-top: none; height: 1; }}
"""


def shadows() -> ComposeResult:
    yield Static(classes="shadow s2")
    yield Static(classes="shadow s1")


class Shadow(Chapter):
    """Chapter, plus the website's hard offset shadow, used as the focus marker."""

    SUMMARY = (
        "chapter + the hero's blue/magenta offset shadow, used as the focus marker"
    )
    CSS = AgentApp.CSS + CHAPTER_CSS + SHADOW_CSS

    def compose(self) -> ComposeResult:
        # Same widget tree as AgentApp.compose, each panel wrapped in a frame
        # whose back layer is the shadow.
        with Horizontal(id="main"):
            with Container(id="conv-frame", classes="frame"):
                yield from shadows()
                with VerticalScroll(id="conversation", classes="body"):
                    yield Static(
                        Text.from_ansi(render_banner(self.model, color=True)),
                        id="banner",
                    )
            with Container(id="tools-frame", classes="frame"):
                yield from shadows()
                yield ToolPanel(id="tools", classes="body")
        yield Static("", id="status")
        with Container(id="prompt-frame", classes="frame"):
            yield from shadows()
            yield PromptArea(
                placeholder="Send a message",
                id="prompt",
                soft_wrap=True,
                classes="body",
            )
        yield Footer()


PAPER_CSS = f"""
Screen {{ background: {PAPER}; }}
#conversation {{ border: solid {INK}; border-title-color: {INK}; background: {PAPER}; }}
#tools {{ border: solid {INK}; border-title-color: {INK}; background: {PAPER_3}; }}
#conversation:focus-within {{ border-title-color: {MAGENTA}; }}
#tools:focus-within {{ border-title-color: {BLUE}; }}
#prompt {{ border: solid {INK}; border-title-color: {INK}; background: {PAPER_2}; }}
#prompt:focus {{ border: solid {BLUE}; border-title-color: {BLUE}; }}
ToolPanel #details {{ border-top: solid {INK}; color: {PAPER_MUTED}; }}
ToolRow .kind {{ color: {PAPER_MUTED}; text-style: none; }}
ToolRow.running .bullet {{ color: $warning; }}
ToolRow.ok .bullet {{ color: $success; }}
ToolRow.failed .bullet {{ color: {MAGENTA}; }}
ToolRow.-highlight {{ background: {PAPER_2}; }}
ListView:focus > ToolRow.-highlight {{ background: {LIME}; color: {INK}; }}
.message.user {{ background: transparent; padding: 0; }}
#status {{ color: {PAPER_MUTED}; }}
"""

PAPER_PREFIXES = {
    "user": ("you › ", f"bold {MAGENTA}"),
    "assistant": ("agent › ", f"bold {BLUE}"),
    "error": ("! ", f"bold {MAGENTA}"),
}


class Paper(Draft):
    SUMMARY = (
        "the website's paper/ink page as a light theme (opt-in, e.g. --theme paper)"
    )
    THEME = PAPER_THEME
    TITLES = ("01 / conversation", "02 / tools", "03 / message")
    ROW = SquareRow
    PREFIXES = PAPER_PREFIXES
    STATUS = True
    CSS = AgentApp.CSS + PAPER_CSS


INLINE_CSS = f"""
.inline-tool {{
    height: 1;
    margin: 0 0 0 2;
    padding: 0 1;
    border-left: tall {INK_RULE};
    color: {INK_MUTED};
    background: {INK_2};
    text-wrap: nowrap;
    text-overflow: ellipsis;
}}
.inline-tool.ok {{ border-left: tall {LIME}; }}
.inline-tool.failed {{ border-left: tall {MAGENTA}; }}
.inline-tool.running {{ border-left: tall $warning; }}
"""


class Inline(Chapter):
    """Chapter, with tool calls echoed in the conversation as in the hero mock-up."""

    SUMMARY = (
        "tool calls inline in the conversation (hero style); side panel = inspector"
    )
    INLINE_TOOLS = True
    CSS = AgentApp.CSS + CHAPTER_CSS + INLINE_CSS


# --- round 2: feedback on round 1 ----------------------------------------------
#
# - two neutral grounds only: paper grey (light) and ink (dark)
# - the three areas carry the three brand colours, as in `sharp`:
#   conversation = magenta, tools = blue, message = lime
# - the status line above the prompt (from `shadow`): state, turn / max, model;
#   room on the right for directory and branch later
# - `you ›` / `agent ›` in two colours
# - no tool calls repeated in the conversation


class PipRow(ToolRow):
    """Tool row with a square pip that is hollow while running, filled when done."""

    PIPS: ClassVar[dict[str, str]] = {
        "running": "□",
        "ok": "■",
        "failed": "■",
        "cancelled": "–",
    }

    def compose(self) -> ComposeResult:
        yield Static(self.PIPS["running"], classes="bullet")
        yield Static(self.tool.kind.lower(), classes="kind", markup=False)
        yield Static(self.tool.subject, classes="cmd", markup=False)

    def set_status(self, status: Status) -> None:
        super().set_status(status)
        self.query_one(".bullet", Static).update(self.PIPS[status])


def duo_css(
    *,
    ground: str,
    raised: str,
    rule: str,
    muted: str,
    text: str,
    prompt: str,
) -> str:
    """The shared layout; only the neutrals differ per mode.

    The brand colours are the same in both modes, also where they are text
    on paper (the unfocused "message" title in lime), by choice.
    """
    return f"""
Screen {{ background: {ground}; }}
#conversation, #tools {{ background: {ground}; }}
#conversation, #tools, #prompt {{ border-title-style: bold; }}
#prompt {{ background: {prompt}; }}
/* Each area keeps its colour as a line. Its title is coloured text, and
   becomes a coloured label with ink text while the area has focus. */
#conversation {{ border: solid {MAGENTA}; border-title-color: {MAGENTA}; }}
#tools {{ border: solid {BLUE}; border-title-color: {BLUE}; }}
#prompt {{ border: solid {LIME}; border-title-color: {LIME}; }}
#conversation:focus-within {{
    border-title-color: {INK};
    border-title-background: {MAGENTA};
}}
#tools:focus-within {{
    border-title-color: {INK};
    border-title-background: {BLUE};
}}
#prompt:focus {{ border-title-color: {INK}; border-title-background: {LIME}; }}
ToolPanel #details {{ border-top: solid {rule}; color: {muted}; }}
ToolRow .kind {{ color: {muted}; text-style: none; }}
ToolRow.running .bullet {{ color: {muted}; }}
ToolRow.ok .bullet {{ color: {LIME}; }}  /* a mark, not text: lime in both modes */
ToolRow.failed .bullet {{ color: {MAGENTA}; }}
ToolRow.cancelled .bullet {{ color: {muted}; }}
ToolRow.-highlight {{ background: {raised}; }}
ListView:focus > ToolRow.-highlight {{ background: {BLUE}; color: {INK}; }}
ListView:focus > ToolRow.-highlight .kind,
ListView:focus > ToolRow.-highlight .cmd {{ color: {INK}; }}
.message.user {{ background: transparent; padding: 0; }}
.message {{ color: {text}; }}
#status {{ background: {raised}; color: {muted}; padding: 0 1; margin: 0 0; }}
Footer {{ background: {raised}; }}
"""


class Duo(Draft):
    """Round-2 base: one neutral ground, three brand colours, a status line."""

    TITLES = ("conversation", "tools", "message")
    ROW = PipRow
    MUTED: ClassVar[str] = INK_MUTED

    @classmethod
    def prefixes(cls) -> dict[str, tuple[str, str]]:
        return {
            "user": ("you › ", f"bold {MAGENTA}"),
            "assistant": ("agent › ", f"bold {BLUE}"),
            "error": ("error › ", f"bold {MAGENTA}"),
        }

    def __init__(self) -> None:
        super().__init__()
        self.turn: int | None = None

    def on_mount(self) -> None:
        self.render_status()

    async def add_message(self, text: str, role: str) -> None:
        label, style = self.prefixes().get(role, ("", ""))
        body = text.removeprefix("> ") if role == "user" else text
        conversation = self.query_one("#conversation", VerticalScroll)
        message = Static(Text.assemble((label, style), body), classes=f"message {role}")
        await conversation.mount(message)
        conversation.scroll_end(animate=False)

    def render_status(self) -> None:
        """`■ running │ turn 04 / 10 │ qwen3-coder:30b`, idle shows `□ ready`."""
        sep = ("  │  ", self.MUTED)
        if self.turn is None:
            state = Text.assemble(("□ ", self.MUTED), ("ready", "bold"))
            turn = f"turn –– / {self.max_turns}"
        else:
            state = Text.assemble(("■ ", LIME), ("running", "bold"))
            turn = f"turn {self.turn + 1:02d} / {self.max_turns}"
        status = Text.assemble(state, sep, turn, sep, self.model)
        # Later: directory and branch, e.g. `│  ~/koding-agent  ⎇ main`
        self.query_one("#status", Static).update(status)

    def on_turn_started(self, message: TurnStarted) -> None:
        message.prevent_default()
        self.turn = message.turn
        self.render_status()

    def on_turn_finished(self, message: TurnFinished) -> None:
        message.prevent_default()
        self.busy = False
        self.turn = None
        self.render_status()

    async def reset_session(self) -> None:
        await super().reset_session()
        self.turn = None
        self.render_status()


class DuoDark(Duo):
    SUMMARY = "round 2, dark: ink ground, magenta/blue/lime areas, status line"
    THEME = INK_THEME
    CSS = AgentApp.CSS + duo_css(
        ground=INK,
        raised=INK_2,
        rule=INK_RULE,
        muted=INK_MUTED,
        text=INK_TEXT,
        prompt=INK,
    )


DUO_LIGHT_THEME = Theme(
    name="koding-paper-duo",
    primary=BLUE,
    secondary=MAGENTA,
    accent=LIME,
    success="#3E7A00",
    warning="#B36B00",
    error=MAGENTA,
    foreground=INK,
    background=PAPER,
    surface=PAPER_2,
    panel=PAPER_3,
    boost=PAPER_3,
    dark=False,
    variables={
        **PAPER_THEME.variables,
        "footer-key-foreground": INK,  # no lime chips: keep the footer neutral
        "footer-key-background": "transparent",
    },
)


class DuoLight(Duo):
    SUMMARY = "round 2, light: paper ground, magenta/blue/lime areas, status line"
    THEME = DUO_LIGHT_THEME
    MUTED = PAPER_MUTED
    CSS = AgentApp.CSS + duo_css(
        ground=PAPER,
        raised=PAPER_3,
        rule=PAPER_RULE,
        muted=PAPER_MUTED,
        text=INK,
        prompt=PAPER_2,
    )


DRAFTS: dict[str, type[Draft]] = {
    "dark": DuoDark,
    "light": DuoLight,
    "current": Current,
    "sharp": Sharp,
    "chapter": Chapter,
    "shadow": Shadow,
    "paper": Paper,
    "inline": Inline,
}


# --- the scripted session ------------------------------------------------------


def bash(id_: str, cmd: str, stdout: str = "", stderr: str = "", code: int = 0):
    return BashCall(id=id_, cmd=cmd), BashResult.completed(cmd, stdout, stderr, code)


SESSION = [
    bash(
        "1",
        "uv run pytest -q",
        stdout="F..........\nFAILED tests/core/test_loop.py::test_timeout\n"
        "1 failed, 42 passed in 1.2s",
        code=1,
    ),
    bash(
        "2",
        "sed -n '80,160p' src/koding_agent/core/loop.py",
        stdout="async def run_agent(...):\n    ...",
    ),
    bash("3", "uv run pytest -q", stdout="43 passed in 1.1s"),
]
RUNNING = BashCall(id="4", cmd="uv run ruff check")
RUFF_OK = BashResult.completed(RUNNING.cmd, "All checks passed!", "", 0)


async def play(app: Draft, pause: Callable[[], Awaitable[object]]) -> None:
    """Fill the app with a short session, the way the core would report it."""
    await app.add_message("> fix the failing test", "user")
    for turn, (call, result) in enumerate(SESSION):
        app.post_message(TurnStarted(turn, app.max_turns))
        app.post_message(ToolStarted(call))
        await pause()
        app.post_message(ToolFinished(call, result))
        await pause()
    await app.add_message(
        "The timeout came from the parent task, not the command. "
        "Patched loop.py; tests pass.",
        "assistant",
    )
    app.post_message(TurnStarted(3, app.max_turns))
    app.post_message(ToolStarted(RUNNING))
    await pause()
    app.query_one("#prompt", PromptArea).insert("now run the linter as well")


async def snapshot(name: str, out: Path, size: tuple[int, int]) -> Path:
    app = DRAFTS[name]()
    async with app.run_test(size=size) as pilot:
        await play(app, pilot.pause)
        await pilot.pause()
        app.action_focus_tools()  # show the details of a tool call
        tool_list = app.query_one("#tool-list")
        tool_list.index = 0  # pyright: ignore[reportAttributeAccessIssue]
        await pilot.pause()
        app.action_focus_prompt()
        await pilot.pause()
        path = Path(app.save_screenshot(f"{name}.svg", path=str(out)))
        if isinstance(app, Duo):  # also show the idle status line
            app.post_message(ToolFinished(RUNNING, RUFF_OK))
            app.post_message(TurnFinished())
            await pilot.pause()
            app.save_screenshot(f"{name}-idle.svg", path=str(out))
            app.action_focus_tools()  # focus moves: the label moves with it
            await pilot.pause()
            app.save_screenshot(f"{name}-tools.svg", path=str(out))
        return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Render the TUI design drafts.")
    parser.add_argument("--out", type=Path, default=Path("tui-drafts"))
    parser.add_argument("--size", default="140x40", help="COLSxROWS")
    parser.add_argument("--live", choices=DRAFTS, help="run one draft interactively")
    parser.add_argument("names", nargs="*", help=f"any of: {', '.join(DRAFTS)}")
    args = parser.parse_args()
    if args.live:
        app = DRAFTS[args.live]()

        async def on_ready() -> None:
            await play(app, lambda: asyncio.sleep(0.4))

        app.call_after_refresh(lambda: app.run_worker(on_ready()))
        app.run()
        return
    cols, rows = (int(n) for n in args.size.split("x"))
    args.out.mkdir(parents=True, exist_ok=True)
    for name in args.names or DRAFTS:
        path = asyncio.run(snapshot(name, args.out, (cols, rows)))
        print(f"{name:<8} {path}  — {DRAFTS[name].SUMMARY}")


if __name__ == "__main__":
    main()
