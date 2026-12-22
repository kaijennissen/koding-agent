"""Render the README screenshot: the TUI in both themes, split diagonally.

    uv run python scripts/readme_screenshot.py            # docs/images/tui-themes.png
    uv run python scripts/readme_screenshot.py --svg      # also keep the SVG

Nothing is executed: the model is a stub, and the session is scripted by posting
the same events the core would. The two Textual SVG exports are stacked in one
SVG, each clipped to its side of the diagonal, and headless Chrome turns that
into the PNG. Chrome is used because it loads the SVG's web font (Fira Code, from
a CDN, so this needs network access) and places the text runs exactly; librsvg
does neither. Set CHROME to the executable if it is not found.
"""

import argparse
import asyncio
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

from koding_agent.core import (
    BashCall,
    BashResult,
    Context,
    LlmReply,
    Message,
    Skill,
    SkillLibrary,
    ToolEnd,
    ToolStart,
    TurnStart,
)
from koding_agent.tui.app import AgentApp, PromptArea
from koding_agent.tui.themes import LIME

OUT = Path(__file__).resolve().parent.parent / "docs" / "images" / "tui-themes.png"
SIZE = (124, 34)
WIDTH_PX = 2090
CHROMES = (
    "google-chrome",
    "chromium",
    "chrome",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)
MODEL = "qwen4:35b-a3b-mlx-bf16"

DONE = [
    BashCall(id="1", cmd="uv run pytest -q"),
    BashCall(id="2", cmd="sed -n '80,160p' src/koding_agent/core/loop.py"),
    BashCall(id="3", cmd="uv run pytest -q"),
]
RESULTS = [
    BashResult.completed(
        DONE[0].cmd,
        stdout="F..........\nFAILED tests/core/test_loop.py::test_timeout\n"
        "1 failed, 42 passed in 1.2s",
        stderr="",
        returncode=1,
    ),
    BashResult.completed(
        DONE[1].cmd,
        stdout="async def run_agent(...):\n    ...",
        stderr="",
        returncode=0,
    ),
    BashResult.completed(
        DONE[2].cmd, stdout="43 passed in 1.1s", stderr="", returncode=0
    ),
]
RUNNING = BashCall(id="4", cmd="uv run ruff check")

ANSWER = (
    "The timeout came from the parent task, not the command: the deadline was "
    "started before the model call, so slow replies used it up.\n\n"
    "I moved it into run_agent, around the command only. The failing test "
    "passes now and the other 42 still do."
)


async def never(_messages: list[Message]) -> LlmReply:
    raise AssertionError("the screenshot never calls the model")


async def export(theme: str) -> str:
    """The SVG of one theme, filled with the scripted session."""
    skill = Skill("show-me", "", "", Path("."))
    app = AgentApp(
        never,
        model=MODEL,
        theme=theme,
        context=Context(Path("AGENTS.md"), ""),
        skills=SkillLibrary({skill.name: skill}),
    )
    async with app.run_test(size=SIZE) as pilot:
        await app.add_message("fix the failing test", role="user")
        for call, result in zip(DONE, RESULTS, strict=True):
            app.forward_event(ToolStart(call))
            app.forward_event(ToolEnd(call, result))
        await app.add_message(ANSWER, role="assistant")
        await app.add_message("now run the linter as well", role="user")
        app.forward_event(TurnStart(3, app.max_turns))
        app.forward_event(ToolStart(RUNNING))
        await pilot.pause()
        app.action_focus_tools()  # show the details of the failed test run
        app.query_one("#tool-list").index = 0  # pyright: ignore[reportAttributeAccessIssue]
        await pilot.pause()
        app.action_focus_prompt()
        app.query_one("#prompt", PromptArea).insert("and keep the change small")
        await pilot.pause()
        return app.export_screenshot(title="koding agent")


def split(dark: str, light: str) -> tuple[str, float, float]:
    """One SVG, and its size: `dark` left of the diagonal, `light` right of it."""
    box = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', dark)
    assert box, "unexpected SVG from Textual"
    w, h = float(box[1]), float(box[2])
    top, bottom = w * 0.62, w * 0.38  # where the diagonal meets the top and bottom

    def place(svg: str) -> str:
        return svg.replace("<svg ", f'<svg x="0" y="0" width="{w}" height="{h}" ', 1)

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">
<defs>
<clipPath id="left"><polygon points="0,0 {top},0 {bottom},{h} 0,{h}"/></clipPath>
<clipPath id="right"><polygon points="{top},0 {w},0 {w},{h} {bottom},{h}"/></clipPath>
</defs>
<g clip-path="url(#left)">{place(dark)}</g>
<g clip-path="url(#right)">{place(light)}</g>
<line x1="{top}" y1="0" x2="{bottom}" y2="{h}" stroke="{LIME}" stroke-width="3"/>
</svg>
"""
    return svg, w, h


def find_chrome() -> str:
    for candidate in (os.environ.get("CHROME"), *CHROMES):
        if candidate and (path := shutil.which(candidate)):
            return path
    raise SystemExit("Chrome not found: install it or set CHROME to its path")


def to_png(svg_path: Path, png_path: Path, w: float, h: float) -> None:
    """Screenshot the SVG at WIDTH_PX wide, with a transparent background."""
    subprocess.run(
        [
            find_chrome(),
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--default-background-color=00000000",
            "--virtual-time-budget=5000",  # let the web font load
            f"--force-device-scale-factor={WIDTH_PX / w}",
            f"--window-size={math.ceil(w)},{math.ceil(h)}",
            f"--screenshot={png_path}",
            svg_path.resolve().as_uri(),
        ],
        check=True,
        capture_output=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--svg", action="store_true", help="also write the SVG")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()

    svg, w, h = split(asyncio.run(export("dark")), asyncio.run(export("light")))
    svg_path = args.out.with_suffix(".svg")
    svg_path.write_text(svg, encoding="utf-8")
    to_png(svg_path, args.out, w, h)
    if not args.svg:
        svg_path.unlink()
    print(args.out)


if __name__ == "__main__":
    main()
