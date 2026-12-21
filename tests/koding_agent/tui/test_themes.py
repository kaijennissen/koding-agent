"""Dark and light share one stylesheet, which uses variables only our themes define."""

import pytest
from textual.color import Color

from fakes import replies
from koding_agent.cli import THEMES as CLI_THEMES
from koding_agent.tui.app import AgentApp
from koding_agent.tui.themes import BLUE, DARK, LIGHT, LIME, MAGENTA, THEMES

AREAS = {"#conversation": MAGENTA, "#tools": BLUE, "#prompt": LIME}


def is_colour(actual: Color, hex_colour: str) -> bool:
    """Equal up to the rounding Textual's colour system adds to theme colours."""
    expected = Color.parse(hex_colour)
    return all(abs(a - b) <= 2 for a, b in zip(actual.rgb, expected.rgb, strict=True))


def test_the_cli_offers_exactly_the_themes_the_tui_has() -> None:
    assert set(CLI_THEMES) == set(THEMES)


async def test_dark_is_the_default() -> None:
    app = AgentApp(replies(), model="m")
    async with app.run_test():
        assert app.current_theme is DARK


@pytest.mark.parametrize("name", THEMES)
async def test_each_theme_is_applied(name: str) -> None:
    """Starting at all proves the theme defines every variable the stylesheet uses."""
    app = AgentApp(replies(), model="m", theme=name)
    async with app.run_test():
        assert app.current_theme is THEMES[name]
        assert app.screen.styles.background == Color.parse(THEMES[name].background)


async def test_the_palette_offers_only_our_themes() -> None:
    """Textual's built-in themes lack our variables; picking one would crash."""
    app = AgentApp(replies(), model="m")
    async with app.run_test():
        assert set(app.available_themes) == {t.name for t in THEMES.values()}


async def test_the_theme_can_be_switched_while_running() -> None:
    app = AgentApp(replies(), model="m")
    async with app.run_test() as pilot:
        app.theme = LIGHT.name  # what picking it in the command palette does
        await pilot.pause()
        assert app.screen.styles.background == Color.parse(LIGHT.background)


async def test_focus_moves_the_filled_title_between_the_areas() -> None:
    app = AgentApp(replies(), model="m")
    async with app.run_test() as pilot:
        conversation, tools, prompt = (app.query_one(s) for s in AREAS)

        def filled() -> list[bool]:
            return [
                is_colour(area.styles.border_title_background, colour)
                for area, colour in zip(
                    (conversation, tools, prompt), AREAS.values(), strict=True
                )
            ]

        assert filled() == [False, False, True]  # the prompt starts focused
        app.action_focus_tools()
        await pilot.pause()
        assert filled() == [False, True, False]
        conversation.focus()
        await pilot.pause()
        assert filled() == [True, False, False]
