"""The banner shows name, version and model, and stays plain without colour."""

import re

import pytest

from koding_agent import __version__
from koding_agent.banner import (
    BRAND,
    GRADIENT,
    LOGO,
    LOGO_COLOURS,
    LogoColours,
    render_banner,
    render_logo,
    render_prompt,
)


def colours_used(lines: list[str]) -> set[str]:
    """'#RRGGBB' of every 24-bit foreground or background escape in `lines`."""
    found = re.findall(r"\033\[[34]8;2;(\d+);(\d+);(\d+)m", "".join(lines))
    return {"#" + "".join(f"{int(c):02X}" for c in rgb) for rgb in found}


def test_plain_banner_has_name_version_and_model() -> None:
    banner = render_banner("some-model", color=False)

    assert "koding agent" in banner
    assert f"v{__version__}" in banner
    assert "some-model" in banner
    assert "\033[" not in banner


def test_color_banner_uses_ansi_codes() -> None:
    assert "\033[" in render_banner("some-model", color=True)


def test_logo_pixels_are_a_rectangle_of_gradient_stops() -> None:
    assert len(LOGO) % 2 == 0  # two pixel rows per terminal line
    assert len({len(row) for row in LOGO}) == 1
    assert set("".join(LOGO)) == {*GRADIENT, "."}
    assert {letter for letter, _ in GRADIENT.values()} == set("kai")


def test_letters_paint_only_the_three_brand_colours() -> None:
    assert colours_used(render_logo(color=True, colours="letters")) == set(
        BRAND.values()
    )


def test_gradient_paints_every_stop_and_is_the_default() -> None:
    gradient = render_logo(color=True, colours="gradient")

    assert colours_used(gradient) == {colour for _, colour in GRADIENT.values()}
    assert render_logo(color=True) == gradient


@pytest.mark.parametrize("colours", LOGO_COLOURS)
def test_plain_logo_is_the_same_for_every_colouring(colours: LogoColours) -> None:
    assert render_logo(color=False, colours=colours) == render_logo(color=False)


def test_plain_logo_draws_each_pixel_pair_as_one_block_cell() -> None:
    lines = render_logo(color=False)
    lit_cells = sum(
        t != "." or b != "."
        for top, bottom in zip(LOGO[::2], LOGO[1::2], strict=True)
        for t, b in zip(top, bottom, strict=True)
    )

    assert len(lines) == len(LOGO) // 2
    assert {len(line) for line in lines} == {len(LOGO[0])}
    assert sum(ch in "▀▄█" for line in lines for ch in line) == lit_cells
    assert "\033[" not in "".join(lines)


def test_colour_logo_stacks_two_colours_in_one_cell() -> None:
    # "▀" with the top pixel as foreground and the bottom one as background
    assert any("\033[48;2;" in line for line in render_logo(color=True))


def test_all_text_sits_to_the_right_of_the_logo_in_order() -> None:
    lines = render_banner("m", color=False, context="AGENTS.md").splitlines()
    logo = render_logo(color=False)

    assert len(lines) == len(logo)
    text = [
        line.removeprefix(art).strip() for line, art in zip(lines, logo, strict=True)
    ]
    assert [t for t in text if t] == [
        "koding agent",
        f"v{__version__} · type 'exit' to quit",
        "model:   m",
        "context: AGENTS.md",
        "skills:  -",
    ]


def test_plain_prompt_is_three_chevrons() -> None:
    assert render_prompt(color=False, readline_active=False) == "❯❯❯ "


def test_color_prompt_wraps_codes_only_for_readline() -> None:
    raw = render_prompt(color=True, readline_active=False)
    wrapped = render_prompt(color=True, readline_active=True)

    assert raw.count("❯") == 3 and "\001" not in raw
    assert wrapped.count("\001") == wrapped.count("\002") == 4
    assert wrapped.replace("\001", "").replace("\002", "") == raw


@pytest.mark.parametrize(
    ("context", "expected"), [("AGENTS.md", "context: AGENTS.md"), (None, "context: -")]
)
def test_banner_shows_context(context: str | None, expected: str) -> None:
    assert expected in render_banner("m", color=False, context=context)


def test_banner_lists_skills_sorted() -> None:
    banner = render_banner("m", color=False, skills=["tdd", "polars", "grilling"])

    assert "skills:  grilling, polars, tdd" in banner


def test_banner_without_skills_shows_dash() -> None:
    assert "skills:  -" in render_banner("m", color=False)
