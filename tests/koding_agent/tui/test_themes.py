"""Dark and light share one stylesheet, so both must resolve every variable it uses."""

import pytest
from textual.color import Color

from fakes import replies
from koding_agent.cli import THEMES as CLI_THEMES
from koding_agent.tui.app import AgentApp
from koding_agent.tui.themes import (
    BLUE,
    DEFAULT_THEME,
    LIME,
    MAGENTA,
    THEMES,
)

BRAND = {
    "#conversation": MAGENTA,
    "#tools": BLUE,
    "#prompt": LIME,
}


def is_colour(actual: Color, hex_colour: str) -> bool:
    """Equal up to the rounding Textual's colour system adds to theme colours."""
    expected = Color.parse(hex_colour)
    return all(abs(a - b) <= 2 for a, b in zip(actual.rgb, expected.rgb, strict=True))


def make_app(theme: str | None = None) -> AgentApp:
    llm = replies()
    return (
        AgentApp(llm, model="m") if theme is None else AgentApp(llm, "m", theme=theme)
    )


def test_the_cli_offers_exactly_the_themes_the_tui_has() -> None:
    assert set(CLI_THEMES) == set(THEMES)


async def test_dark_is_the_default() -> None:
    app = make_app()
    async with app.run_test():
        assert app.current_theme is THEMES[DEFAULT_THEME]
        assert DEFAULT_THEME == "dark"


@pytest.mark.parametrize("name", THEMES)
async def test_each_theme_is_applied(name: str) -> None:
    app = make_app(name)
    async with app.run_test():
        assert app.current_theme is THEMES[name]
        assert app.screen.styles.background == Color.parse(THEMES[name].background)


@pytest.mark.parametrize("name", THEMES)
@pytest.mark.parametrize("selector,colour", BRAND.items())
async def test_each_area_keeps_its_brand_colour_in_both_themes(
    name: str, selector: str, colour: str
) -> None:
    app = make_app(name)
    async with app.run_test():
        edge = app.query_one(selector).styles.border_top
        assert is_colour(edge[1], colour)


async def test_focus_moves_the_filled_title_between_the_areas() -> None:
    app = make_app()
    async with app.run_test() as pilot:
        conversation, tools, prompt = (app.query_one(s) for s in BRAND)

        def filled() -> list[bool]:
            return [
                is_colour(area.styles.border_title_background, colour)
                for area, colour in zip(
                    (conversation, tools, prompt), BRAND.values(), strict=True
                )
            ]

        assert filled() == [False, False, True]  # the prompt starts focused
        app.action_focus_tools()
        await pilot.pause()
        assert filled() == [False, True, False]
        conversation.focus()
        await pilot.pause()
        assert filled() == [True, False, False]
