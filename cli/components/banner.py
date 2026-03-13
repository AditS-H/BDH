"""
Welcome banner and ASCII art for CLI.
"""

import pyfiglet
from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.align import Align

console = Console()


def create_welcome_banner() -> Panel:
    """Create the welcome banner with ASCII art."""
    
    # Create ASCII art
    ascii_art = pyfiglet.figlet_format("BDH-Claude", font="slant")
    
    # Create rich text object
    title = Text()
    title.append(ascii_art, style="bold cyan")
    
    # Subtitle
    subtitle = Text()
    subtitle.append("🐉 Baby Dragon Hatchling meets Claude 🤖\n", style="bold magenta")
    subtitle.append("\n")
    subtitle.append("Hyper-Intelligent • Stateful • Reliable\n", style="dim cyan")
    subtitle.append("\n")
    subtitle.append("Type /help for commands, /quit to exit", style="italic dim")
    
    # Combine
    content = Text()
    content.append(title)
    content.append("\n")
    content.append(subtitle)
    
    # Create panel
    panel = Panel(
        Align.center(content),
        border_style="bright_blue",
        padding=(1, 2),
    )
    
    return panel


def show_welcome():
    """Display welcome banner."""
    console.print()
    console.print(create_welcome_banner())
    console.print()


def show_session_info(session_name: str, interactions: int, concepts: int):
    """Show session information."""
    info = Text()
    info.append("Session: ", style="dim")
    info.append(session_name, style="bold cyan")
    info.append(" • ", style="dim")
    info.append(f"{interactions} interactions", style="dim")
    info.append(" • ", style="dim")
    info.append(f"{concepts} concepts", style="dim")
    
    console.print(info)
    console.print()
