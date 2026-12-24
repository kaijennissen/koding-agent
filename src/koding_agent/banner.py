"""Start-up banner and input prompt for koding agent.

The logo is the KAI knot: one closed stroke that spells k, a and i, drawn
as pixel art in the three brand colours, either blended into one gradient
(the default) or one colour per letter. The name next to it is plain bold:
"koding agent" has no "i", so there is no letter to carry the lime. Colour
is dropped when stdout is not a terminal or when NO_COLOR is set
(https://no-color.org); the logo keeps its shape in plain block characters.
"""

import os
import sys
from collections.abc import Iterable
from typing import Literal

from koding_agent import __version__


def rgb(hex_color: str, background: bool = False) -> str:
    """24-bit (truecolor) foreground or background escape for a '#RRGGBB' colour."""
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    return f"\033[{48 if background else 38};2;{r};{g};{b}m"


BRAND = {"k": "#FF00D4", "a": "#006FFF", "i": "#A9FF17"}  # magenta, blue, lime
MAGENTA, BLUE, LIME = (rgb(BRAND[letter]) for letter in "kai")
DIM = "\033[2m"
GREY = rgb("#888888")  # secondary info (tool calls)
BOLD = "\033[1m"
RESET = "\033[0m"


type LogoColours = Literal["gradient", "letters"]
LOGO_COLOURS: tuple[LogoColours, ...] = ("gradient", "letters")
DEFAULT_LOGO_COLOURS: LogoColours = "gradient"

# The KAI knot at 32 px, as hard pixels ("." is empty). Rasterised from the
# vector logo with an 8x8 supersample per pixel, lit at 35% coverage, then
# trimmed. Each terminal line shows two of these rows. A pixel's character is
# one stop of the gradient that runs along the stroke (see GRADIENT).
LOGO = (
    "...................34.......",
    "..................334.......",
    "..................3.45......",
    ".................22.55......",
    ".................2...5......",
    "................22.F.5......",
    "...............11.FF.66.....",
    "...............1.FFFF66.....",
    "..............11.F.FF.6.....",
    "..............0.FF..F.7.....",
    ".............00.F...F.77....",
    "............00.FF...GG77....",
    "............0.FF....GG.8....",
    "...........00.F......G.8....",
    "...........0.FF......G.88...",
    "0K........00.F.......GG88...",
    "00KK.....00.FF.......GG.8...",
    "00.KKK...0.FF.........G.8...",
    ".0...KK.00.F..........G.88..",
    ".0....K00..FF.........GG88..",
    ".00....00JJ.FFF.......GG.9..",
    ".00...00..JJ..FEE......H.9..",
    "..0...0....JJJ..EE.....H.99.",
    "..0..00......JJJ.EDD...HHAA.",
    "..00.0.........II..DDC.HH.A.",
    "..0000..........III..CCHH.A.",
    "...00.............III.CCH.AA",
    "...0................II..HHBB",
    ".....................IIIHHBB",
    ".......................IIH..",
)

# Gradient stops in order along the stroke: the letter the stop belongs to and
# its colour. The three letters blend into each other (mixed in OKLab); the
# "letters" colouring paints every stop in its letter's brand colour instead.
GRADIENT = {
    "0": ("k", "#FF00D4"),
    "1": ("k", "#F95EC6"),
    "2": ("k", "#F47CBB"),
    "3": ("k", "#EE95AE"),
    "4": ("i", "#E6ACA0"),
    "5": ("i", "#DCC08F"),
    "6": ("i", "#D0D47B"),
    "7": ("i", "#C2E761"),
    "8": ("i", "#A2FA3F"),
    "9": ("i", "#82E485"),
    "A": ("i", "#6DD69F"),
    "B": ("i", "#59C7B5"),
    "C": ("a", "#2FA7D8"),
    "D": ("a", "#1995E7"),
    "E": ("a", "#0380F5"),
    "F": ("a", "#006FFF"),
    "G": ("a", "#726AF4"),
    "H": ("a", "#9863ED"),
    "I": ("k", "#B958E6"),
    "J": ("k", "#D747DE"),
    "K": ("k", "#F12CD8"),
}


def use_color() -> bool:
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ


def pixel_colour(pixel: str, colours: LogoColours) -> str | None:
    """The '#RRGGBB' colour of one LOGO pixel, or None for an empty one."""
    if pixel == ".":
        return None
    letter, gradient = GRADIENT[pixel]
    return gradient if colours == "gradient" else BRAND[letter]


def render_logo(color: bool, colours: LogoColours = DEFAULT_LOGO_COLOURS) -> list[str]:
    """The logo as terminal lines, two pixel rows per line in half blocks.

    A cell lit top and bottom in different colours uses the top colour as
    foreground and the bottom one as background; unlit halves stay the
    terminal's own background.
    """

    def cell(top: str | None, bottom: str | None) -> str:
        match top, bottom:
            case None, None:
                return " "
            case str(), None:
                return f"{rgb(top)}▀{RESET}" if color else "▀"
            case None, str():
                return f"{rgb(bottom)}▄{RESET}" if color else "▄"
            case str(), str() if top == bottom or not color:
                return f"{rgb(top)}█{RESET}" if color else "█"
            case str(), str():
                return f"{rgb(top)}{rgb(bottom, background=True)}▀{RESET}"

    return [
        "".join(
            cell(pixel_colour(t, colours), pixel_colour(b, colours))
            for t, b in zip(top, bottom, strict=True)
        )
        for top, bottom in zip(LOGO[::2], LOGO[1::2], strict=True)
    ]


def render_banner(
    model: str,
    color: bool,
    context: str | None = None,
    skills: Iterable[str] = (),
    logo_colours: LogoColours = DEFAULT_LOGO_COLOURS,
) -> str:
    def paint(text: str, *codes: str) -> str:
        return f"{''.join(codes)}{text}{RESET}" if color else text

    name = paint("koding agent", BOLD)
    meta = paint(f"v{__version__} · type 'exit' to quit", DIM)

    details = {
        "model": model,
        "context": context or "-",
        "skills": ", ".join(sorted(skills)) or "-",
    }
    rows = [paint(f"{f'{label}:':<9}{value}", DIM) for label, value in details.items()]

    # the text column sits to the right of the knot, centred on its height
    info = [name, meta, *rows]
    logo = render_logo(color, logo_colours)
    top = (len(logo) - len(info)) // 2
    lines = [
        f"{line}   {info[i - top]}" if 0 <= i - top < len(info) else line
        for i, line in enumerate(logo)
    ]
    return "\n".join(lines) + "\n"


def print_banner(
    model: str,
    context: str | None = None,
    skills: Iterable[str] = (),
    logo_colours: LogoColours = DEFAULT_LOGO_COLOURS,
) -> None:
    print(
        render_banner(
            model,
            color=use_color(),
            context=context,
            skills=skills,
            logo_colours=logo_colours,
        )
    )


def render_prompt(color: bool, readline_active: bool) -> str:
    """Input prompt: three chevrons in the k/a/i brand colours.

    When readline drives input() it counts escape codes as visible text and
    misplaces the cursor while editing; wrapping each code in \\001...\\002
    marks it as zero-width.
    """
    if not color:
        return "❯❯❯ "

    def code(seq: str) -> str:
        return f"\001{seq}\002" if readline_active else seq

    return f"{code(MAGENTA)}❯{code(BLUE)}❯{code(LIME)}❯{code(RESET)} "


def prompt_text() -> str:
    return render_prompt(color=use_color(), readline_active="readline" in sys.modules)
