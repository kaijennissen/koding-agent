"""Dark and light share one stylesheet, which uses variables only our themes define."""

import pytest
from textual.app import InvalidThemeError

from fakes import replies
from koding_agent.tui import DEFAULT_THEME, THEME_NAMES
from koding_agent.tui.app import AgentApp
from koding_agent.tui.themes import DARK, THEMES

AREAS = ("#conversation", "#tools", "#prompt")


def test_every_theme_name_has_a_theme() -> None:
    assert tuple(THEMES) == THEME_NAMES


async def test_dark_is_the_default() -> None:
    assert THEMES[DEFAULT_THEME] is DARK
    app = AgentApp(replies(), model="m")
    async with app.run_test():
        assert app.current_theme is DARK


@pytest.mark.parametrize("name", THEMES)
async def test_each_theme_is_applied(name: str) -> None:
    """Starting at all proves the theme defines every variable the stylesheet uses."""
    app = AgentApp(replies(), model="m", theme=name)
    async with app.run_test():
        assert app.current_theme is THEMES[name]


async def test_the_palette_offers_only_our_themes() -> None:
    """Textual's built-in themes lack our variables; picking one would crash."""
    app = AgentApp(replies(), model="m")
    async with app.run_test():
        assert set(app.available_themes) == {t.name for t in THEMES.values()}
        with pytest.raises(InvalidThemeError):
            app.theme = "nord"


async def test_focus_fills_the_title_of_the_focused_area_only() -> None:
    app = AgentApp(replies(), model="m")
    async with app.run_test() as pilot:

        def filled() -> list[str]:
            return [
                area
                for area in AREAS
                if app.query_one(area).styles.border_title_background.a > 0
            ]

        assert filled() == ["#prompt"]  # the prompt starts focused
        app.action_focus_tools()
        await pilot.pause()
        assert filled() == ["#tools"]
        app.query_one("#conversation").focus()
        await pilot.pause()
        assert filled() == ["#conversation"]
