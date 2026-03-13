"""
Table display for stats and graph visualization.
"""

from rich.console import Console
from rich.table import Table
from rich.tree import Tree
from rich.panel import Panel

console = Console()


def show_memory_graph_table(nodes: list, edges: list):
    """Display memory graph as a table."""
    
    # Nodes table
    nodes_table = Table(title="🧠 Graph Nodes (Concepts)", border_style="bright_magenta")
    nodes_table.add_column("ID", style="cyan", no_wrap=True)
    nodes_table.add_column("Label", style="white")
    nodes_table.add_column("Importance", justify="center", style="yellow")
    
    for node in nodes[:20]:  # Limit to 20 for readability
        importance_bar = "█" * int(node.get("importance", 0) * 10)
        nodes_table.add_row(
            node.get("id", ""),
            node.get("label", ""),
            importance_bar
        )
    
    if len(nodes) > 20:
        nodes_table.add_row("...", f"... and {len(nodes) - 20} more", "...")
    
    console.print()
    console.print(nodes_table)
    
    # Edges stats
    console.print()
    console.print(f"[bold bright_blue]Total Connections:[/] {len(edges)}")
    console.print()


def show_memory_graph_tree(graph_data: dict):
    """Display memory graph as a tree structure."""
    
    tree = Tree("🧠 [bold magenta]Memory Graph")
    
    # Group nodes by some criteria (e.g., first letter)
    grouped = {}
    for node in graph_data.get("nodes", []):
        label = node.get("label", "Unknown")
        first_char = label[0].upper() if label else "?"
        
        if first_char not in grouped:
            grouped[first_char] = []
        grouped[first_char].append(label)
    
    # Add to tree
    for char in sorted(grouped.keys()):
        branch = tree.add(f"[cyan]{char}[/]")
        for label in grouped[char][:5]:  # Limit to 5 per group
            branch.add(f"[white]{label}[/]")
        
        if len(grouped[char]) > 5:
            branch.add(f"[dim]... and {len(grouped[char]) - 5} more[/]")
    
    panel = Panel(tree, border_style="bright_blue", padding=(1, 2))
    console.print()
    console.print(panel)
    console.print()


def show_sessions_table(sessions: list):
    """Display available sessions."""
    
    table = Table(title="📚 Available Sessions", border_style="bright_cyan")
    table.add_column("Name", style="cyan")
    table.add_column("Created", style="white")
    table.add_column("Messages", justify="right", style="yellow")
    table.add_column("Concepts", justify="right", style="magenta")
    
    for session in sessions:
        table.add_row(
            session.get("name", ""),
            session.get("created_at", ""),
            str(session.get("message_count", 0)),
            str(session.get("concept_count", 0))
        )
    
    console.print()
    console.print(table)
    console.print()
