"""
Enhanced REPL with beautiful chat-like interface.
"""

import sys
import os
import asyncio
from pathlib import Path
from datetime import datetime
from typing import Optional
import time

from rich.console import Console
from rich.live import Live
from rich.markdown import Markdown

from claude_bdh_wrapper.core.state_manager import StateManager
from claude_bdh_wrapper.core.claude_client import ClaudeClient
from claude_bdh_wrapper.core.task_decomposer import TaskDecomposer
from claude_bdh_wrapper.core.verifier import Verifier
from claude_bdh_wrapper.core.concept_extractor import ConceptExtractor
from claude_bdh_wrapper.utils.config import Config
from claude_bdh_wrapper.utils.logger import setup_logger
from claude_bdh_wrapper.utils.code_executor import CodeExecutor, ExecutionPolicy

# Import enhanced CLI components
from claude_bdh_wrapper.cli.components.banner import show_welcome, show_session_info
from claude_bdh_wrapper.cli.components.message_box import (
    render_user_message,
    render_ai_message,
    render_system_message,
    render_code_block,
)
from claude_bdh_wrapper.cli.components.input_prompt import create_input_session, get_user_input
from claude_bdh_wrapper.cli.components.status_indicator import (
    thinking_spinner,
    show_task_breakdown,
    show_stats,
    show_success,
    show_error,
    show_warning,
)
from claude_bdh_wrapper.cli.components.table_display import (
    show_memory_graph_table,
    show_memory_graph_tree,
    show_sessions_table,
)

console = Console()


class EnhancedREPL:
    """
    Enhanced REPL with beautiful chat-like interface.
    """
    
    SPECIAL_COMMANDS = {
        '/help': 'Show help message',
        '/quit': 'Exit the REPL',
        '/exit': 'Exit the REPL',
        '/clear': 'Clear conversation history',
        '/graph': 'Show memory graph',
        '/stats': 'Show session statistics',
        '/save': 'Save current state',
        '/history': 'Show command history',
        '/exec': 'Execute code in the last response',
        '/verify': 'Verify the last response',
        '/context': 'Show current context',
        '/sessions': 'List all sessions',
        '/new': 'Start a new session',
        '/stream': 'Toggle streaming mode',
        '/export': 'Export conversation',
    }
    
    def __init__(
        self,
        config: Config,
        session_name: str = "repl",
        verbose: bool = False
    ):
        """Initialize the enhanced REPL."""
        self.config = config
        self.verbose = verbose
        self.streaming = True
        self.last_response: Optional[str] = None
        self.running = True
        
        # Setup logging
        log_dir = config.logs_dir if config.debug else None
        self.logger = setup_logger("repl", log_dir, verbose)
        
        # Initialize state manager
        db_path = config.data_dir / config.state.db_file
        self.state_manager = StateManager(
            db_path=str(db_path),
            auto_save=config.state.auto_save
        )
        
        # Load or create session
        existing = self.state_manager.load_latest_session()
        if existing is None:
            self.state_manager.create_session(name=session_name)
        
        # Initialize Claude client
        self.claude = ClaudeClient(
            api_key=config.api_key,
            model=config.model.model_name,
            max_tokens=config.model.max_tokens,
            temperature=config.model.temperature,
        )
        
        # Initialize other components
        self.task_decomposer = TaskDecomposer(self.claude)
        self.code_executor = CodeExecutor(
            timeout=config.execution_timeout,
            working_dir=config.data_dir,
            policy=ExecutionPolicy(allow_network=config.execution_allow_network),
        )
        self.verifier = Verifier(self.claude, code_executor=self.code_executor)
        self.concept_extractor = ConceptExtractor(
            claude_client=self.claude,
            use_claude=config.extract_concepts,
        )
        
        # Create input session
        self.input_session = create_input_session()
    
    def show_help(self):
        """Display help message."""
        from rich.table import Table
        
        table = Table(title="Available Commands", border_style="bright_cyan")
        table.add_column("Command", style="cyan", no_wrap=True)
        table.add_column("Description", style="white")
        
        for cmd, desc in self.SPECIAL_COMMANDS.items():
            table.add_row(cmd, desc)
        
        console.print()
        console.print(table)
        console.print()
    
    def handle_command(self, command: str) -> bool:
        """Handle special commands. Returns True if should continue."""
        
        if command in ['/quit', '/exit']:
            render_system_message("Goodbye! 👋", "info")
            return False
        
        elif command == '/help':
            self.show_help()
        
        elif command == '/clear':
            if self.claude:
                self.claude.clear_history()
            self.state_manager.memory_graph.clear()
            console.clear()
            show_welcome()
            show_success("Conversation cleared")
        
        elif command == '/graph':
            graph_data = self.state_manager.memory_graph.to_dict()
            show_memory_graph_tree(graph_data)
        
        elif command == '/stats':
            session = self.state_manager.current_session
            stats = {
                "Session Name": session.name,
                "Interactions": session.interaction_count,
                "Concepts": self.state_manager.memory_graph.node_count,
                "Connections": self.state_manager.memory_graph.edge_count,
                "Created": session.created_at,
            }
            show_stats(stats)
        
        elif command == '/save':
            self.state_manager.save_state()
            show_success("State saved successfully")
        
        elif command == '/stream':
            self.streaming = not self.streaming
            status = "enabled" if self.streaming else "disabled"
            show_success(f"Streaming {status}")
        
        elif command == '/sessions':
            # This would require implementing session listing in state_manager
            show_warning("Sessions listing not yet implemented")
        
        elif command == '/new':
            name = f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            self.state_manager.create_session(name=name)
            show_success(f"Created new session: {name}")
        
        elif command == '/export':
            show_warning("Export not yet implemented")
        
        else:
            show_error(f"Unknown command: {command}")
        
        return True
    
    def process_message(self, user_input: str):
        """Process user message and get AI response."""
        
        # Render user message
        render_user_message(user_input)
        console.print()
        
        # Show thinking indicator
        with thinking_spinner("Thinking..."):
            time.sleep(0.5)  # Brief pause for effect
            
            try:
                context = self.state_manager.get_context_summary(query=user_input)

                # Get response from Claude
                if self.streaming:
                    if self.config.async_streaming:
                        full_response = asyncio.run(self._collect_async_stream(user_input, context))
                    else:
                        full_response = "".join(self.claude.stream(user_input, context))
                    render_ai_message(full_response, streaming=False)
                    self.last_response = full_response
                    
                else:
                    response = self.claude.call(user_input, context)
                    if not response.success:
                        raise RuntimeError(response.error or "Claude call failed")
                    render_ai_message(response.content)
                    self.last_response = response.content

                if self.config.verify_outputs and self.last_response:
                    verification = self.verifier.verify(self.last_response, user_input, context)
                    if not verification.passed:
                        show_warning(
                            f"Verification flagged {len(verification.issues)} issue(s): "
                            f"{verification.status.value}"
                        )
                
                # Extract concepts
                extraction = self.concept_extractor.extract(self.last_response or "", context)
                self.state_manager.memory_graph.update_from_concepts(
                    [c.text for c in extraction.concepts],
                    [(r.source, r.target, r.relation_type) for r in extraction.relations],
                    context_node=user_input[:50],
                )
                
                # Save interaction
                self.state_manager.record_interaction(
                    command=user_input,
                    response=self.last_response or "",
                    verified=self.config.verify_outputs,
                )
                
            except Exception as e:
                show_error(f"Error: {str(e)}")
                self.logger.error(f"Error processing message: {e}", exc_info=True)
        
        console.print()

    async def _collect_async_stream(self, user_input: str, context: str) -> str:
        parts = []
        async for chunk in self.claude.astream(user_input, context):
            parts.append(chunk)
        return "".join(parts)
    
    def run(self):
        """Run the enhanced REPL."""
        
        # Show welcome banner
        console.clear()
        show_welcome()
        
        # Show session info
        session = self.state_manager.current_session
        show_session_info(
            session.name,
            session.interaction_count,
            self.state_manager.memory_graph.node_count
        )
        
        # Main loop
        while self.running:
            try:
                # Get user input
                user_input = get_user_input(self.input_session)
                
                if user_input is None or user_input.strip() == "":
                    continue
                
                user_input = user_input.strip()
                
                # Handle commands
                if user_input.startswith('/'):
                    self.running = self.handle_command(user_input)
                    continue
                
                # Process regular message
                self.process_message(user_input)
                
            except KeyboardInterrupt:
                console.print()
                render_system_message("Interrupted. Type /quit to exit.", "warning")
                console.print()
                continue
            
            except Exception as e:
                show_error(f"Unexpected error: {str(e)}")
                self.logger.error(f"Unexpected error in REPL: {e}", exc_info=True)


def run_enhanced_repl(config: Config, session_name: str = "repl", verbose: bool = False):
    """Run the enhanced REPL."""
    repl = EnhancedREPL(config, session_name, verbose)
    repl.run()
