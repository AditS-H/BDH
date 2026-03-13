"""
Status indicators including spinners and progress bars.
"""

import time
from contextlib import contextmanager
from yaspin import yaspin
from yaspin.spinners import Spinners
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.table import Table
from rich.panel import Panel
from rich.text import Text

console = Console()


@contextmanager
def thinking_spinner(text: str = "Thinking..."):
    """Show a spinner while AI is thinking."""
    with yaspin(Spinners.dots12, text=text, color="magenta") as spinner:
        try:
            yield spinner
        finally:
            spinner.stop()


@contextmanager
def progress_bar(tasks: list):
    """Show progress for multiple tasks."""
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task_ids = {}
        for task in tasks:
            task_ids[task] = progress.add_task(task, total=100)
        
        yield progress, task_ids


def show_task_breakdown(tasks: list):
    """Display task breakdown with status."""
    
    table = Table(title="📋 Task Breakdown", border_style="bright_blue")
    table.add_column("№", justify="center", style="cyan", no_wrap=True)
    table.add_column("Task", style="white")
    table.add_column("Status", justify="center")
    
    status_icons = {
        "pending": "⬜",
        "in_progress": "⏳",
        "complete": "✓",
        "error": "✗",
    }
    
    status_styles = {
        "pending": "dim",
        "in_progress": "yellow",
        "complete": "green",
        "error": "red",
    }
    
    for idx, task in enumerate(tasks, 1):
        task_name = task.get("name", "Unknown")
        status = task.get("status", "pending")
        icon = status_icons.get(status, "⬜")
        style = status_styles.get(status, "dim")
        
        status_text = Text()
        status_text.append(icon, style=style)
        status_text.append(f" {status.replace('_', ' ').title()}", style=style)
        
        table.add_row(str(idx), task_name, status_text)
    
    console.print()
    console.print(table)
    console.print()


def show_stats(stats: dict):
    """Display session statistics."""
    
    table = Table(title="📊 Session Statistics", border_style="bright_blue", show_header=False)
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="white", justify="right")
    
    for key, value in stats.items():
        table.add_row(key, str(value))
    
    console.print()
    console.print(table)
    console.print()


def show_success(message: str):
    """Show success message."""
    text = Text()
    text.append("✓ ", style="bold green")
    text.append(message, style="green")
    console.print(text)


def show_error(message: str):
    """Show error message."""
    text = Text()
    text.append("✗ ", style="bold red")
    text.append(message, style="red")
    console.print(text)


def show_warning(message: str):
    """Show warning message."""
    text = Text()
    text.append("⚠️  ", style="bold yellow")
    text.append(message, style="yellow")
    console.print(text)
