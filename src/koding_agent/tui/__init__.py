"""Textual front end. Imports the core; the core never imports this."""

THEME_NAMES: tuple[str, ...] = (
    "dark",
    "light",
)  # Textual-free, so the CLI can offer them
DEFAULT_THEME = "dark"
