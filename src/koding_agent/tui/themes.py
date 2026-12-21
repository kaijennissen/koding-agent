"""The TUI's colour themes: the banner's brand colours on a dark or a light ground.

Both themes give the same roles to the same colours, so the stylesheet in
`app.py` is written once, in theme variables, and never names a colour:

    $secondary  magenta  conversation, errors, failed tools
    $primary    blue     tools
    $accent     lime     message prompt, finished tools

Only the neutrals differ. The extra variables below are used by that
stylesheet; `text-muted` overrides Textual's derived value.
"""

from textual.theme import Theme

from koding_agent.tui import THEME_NAMES

MAGENTA, BLUE, LIME = "#FF00D4", "#006FFF", "#A9FF17"  # as in banner.py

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

DARK = Theme(
    name="koding-dark",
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
        "ink": INK,  # text on a coloured fill
        "rule": INK_RULE,
        "text-muted": INK_MUTED,
        "prompt-background": INK,
        "footer-background": INK_2,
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

# Lime is a fill and a mark on paper, never text, except the unfocused "message"
# title. That one is a deliberate trade-off: the brand colour wins over contrast.
LIGHT = Theme(
    name="koding-light",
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
        "ink": INK,
        "rule": PAPER_RULE,
        "text-muted": PAPER_MUTED,
        "prompt-background": PAPER_2,
        "footer-background": PAPER_3,
        "footer-key-foreground": INK,
        "footer-key-background": "transparent",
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

THEMES: dict[str, Theme] = dict(zip(THEME_NAMES, (DARK, LIGHT), strict=True))
