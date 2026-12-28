"""The banner shows name, version and model, and stays plain without colour."""

import pytest

from koding_agent import __version__
from koding_agent.banner import render_banner, render_logo, render_prompt


def test_plain_banner_has_name_version_and_model() -> None:
    banner = render_banner("some-model", color=False)

    assert "koding agent" in banner
    assert f"v{__version__}" in banner
    assert "some-model" in banner
    assert "\033[" not in banner


def test_color_banner_uses_ansi_codes() -> None:
    assert "\033[" in render_banner("some-model", color=True)


EXPECTED_PLAIN_LOGO = [
    "                  ▄██       ",
    "                 ▄█ ██      ",
    "                ▄█ ▄ █      ",
    "               █▀▄██▄██     ",
    "              █▀▄█ ▀█ █     ",
    "            ▄█▀▄█   █▄██    ",
    "           ▄█ █▀    ▀█ █    ",
    "▄▄        ▄█ █▀      █▄██   ",
    "██▀█▄▄   █▀▄█▀       ▀█ █   ",
    " █   ▀█▄█▀ █▄         █▄██  ",
    " ██   ▄█▀▀█▄▀▀█▄▄     ▀█ █  ",
    "  █  ▄█    ▀▀█▄▄▀█▄▄   █▄██ ",
    "  ██▄█         ▀█▄▄▀▀█▄██ █ ",
    "   █▀             ▀▀█▄▀▀█▄██",
    "                     ▀▀███▀▀",
]


def test_plain_logo_matches_reviewed_snapshot() -> None:
    assert render_logo(color=False) == EXPECTED_PLAIN_LOGO
    assert render_logo(color=False, colours="letters") == EXPECTED_PLAIN_LOGO


@pytest.fixture
def tiny_logo(monkeypatch: pytest.MonkeyPatch) -> None:
    """Four cell cases: top only, different halves, same halves, bottom only."""
    monkeypatch.setattr("koding_agent.banner.LOGO", ("kia..", ".kai."))
    monkeypatch.setattr(
        "koding_agent.banner.GRADIENT",
        {
            "k": ("k", "#010203"),
            "i": ("i", "#040506"),
            "a": ("a", "#070809"),
        },
    )


def test_gradient_colours_each_pixel_and_is_the_default(
    tiny_logo: None,
) -> None:
    expected = (
        "\033[38;2;1;2;3m▀\033[0m"
        "\033[38;2;4;5;6m\033[48;2;1;2;3m▀\033[0m"
        "\033[38;2;7;8;9m█\033[0m"
        "\033[38;2;4;5;6m▄\033[0m"
        " "
    )

    assert render_logo(color=True) == [expected]
    assert render_logo(color=True) == render_logo(color=True, colours="gradient")


def test_letters_paint_each_pixel_with_its_own_brand_colour(
    tiny_logo: None,
) -> None:
    expected = (
        "\033[38;2;255;0;212m▀\033[0m"
        "\033[38;2;169;255;23m\033[48;2;255;0;212m▀\033[0m"
        "\033[38;2;0;111;255m█\033[0m"
        "\033[38;2;169;255;23m▄\033[0m"
        " "
    )

    assert render_logo(color=True, colours="letters") == [expected]


def test_all_text_sits_to_the_right_of_the_logo_in_order() -> None:
    lines = render_banner("m", color=False, context="AGENTS.md").splitlines()

    assert len(lines) == len(EXPECTED_PLAIN_LOGO)
    assert [line[:28] for line in lines] == EXPECTED_PLAIN_LOGO
    # The 28-column snapshot plus the three-space gap puts text at column 31.
    text = [line[31:].strip() for line in lines]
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
