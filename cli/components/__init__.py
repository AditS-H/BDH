"""
Enhanced CLI components for beautiful terminal UI.
"""

from rich.console import Console
from rich.theme import Theme

# Custom theme for BDH-Claude
BDH_THEME = Theme({
    "user": "bold cyan",
    "ai": "bold magenta",
    "system": "bold green",
    "warning": "bold yellow",
    "error": "bold red",
    "info": "dim cyan",
    "concept": "italic bright_blue",
    "timestamp": "dim white",
    "border": "bright_black",
})

console = Console(theme=BDH_THEME)
