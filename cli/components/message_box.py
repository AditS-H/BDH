"""
Message box rendering for chat-like interface.
"""

from datetime import datetime
from typing import Optional
from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown
from rich.syntax import Syntax
from rich.text import Text
from rich.padding import Padding

console = Console()


def format_timestamp(dt: datetime) -> str:
    """Format timestamp for display."""
    return dt.strftime("%H:%M:%S")


def render_user_message(content: str, timestamp: Optional[datetime] = None) -> None:
    """Render a user message."""
    if timestamp is None:
        timestamp = datetime.now()
    
    # Create header with timestamp
    header = Text()
    header.append("You", style="bold user")
    header.append(" " * 40)
    header.append(format_timestamp(timestamp), style="timestamp")
    
    # Create panel
    panel = Panel(
        Padding(content, (0, 1)),
        title=header,
        title_align="left",
        border_style="user",
        padding=(0, 1),
    )
    
    console.print(panel)


def render_ai_message(content: str, timestamp: Optional[datetime] = None, streaming: bool = False) -> None:
    """Render an AI message with markdown support."""
    if timestamp is None:
        timestamp = datetime.now()
    
    # Create header with timestamp
    header = Text()
    header.append("🐉 BDH-Claude", style="bold ai")
    header.append(" " * 30)
    header.append(format_timestamp(timestamp), style="timestamp")
    
    if streaming:
        header.append(" ", style="dim")
        header.append("⚡", style="blink")
    
    # Render markdown
    md = Markdown(content)
    
    # Create panel
    panel = Panel(
        Padding(md, (0, 1)),
        title=header,
        title_align="left",
        border_style="ai",
        padding=(0, 1),
    )
    
    console.print(panel)


def render_system_message(content: str, message_type: str = "info") -> None:
    """Render a system message."""
    
    # Icon based on type
    icons = {
        "info": "ℹ️",
        "success": "✓",
        "warning": "⚠️",
        "error": "✗",
    }
    
    icon = icons.get(message_type, "ℹ️")
    
    # Create header
    header = Text()
    header.append(f"{icon} System", style=f"bold {message_type}")
    
    # Create panel
    panel = Panel(
        Padding(content, (0, 1)),
        title=header,
        title_align="left",
        border_style=message_type,
        padding=(0, 1),
    )
    
    console.print(panel)


def render_code_block(code: str, language: str = "python") -> None:
    """Render a code block with syntax highlighting."""
    
    syntax = Syntax(
        code,
        language,
        theme="monokai",
        line_numbers=True,
        word_wrap=True,
    )
    
    panel = Panel(
        syntax,
        title=f"🐍 {language.capitalize()}",
        title_align="left",
        border_style="bright_blue",
        padding=(0, 1),
    )
    
    console.print(panel)


def render_thinking_indicator() -> None:
    """Show that AI is thinking."""
    text = Text()
    text.append("🧠 Thinking", style="bold ai")
    console.print(text, end=" ")
