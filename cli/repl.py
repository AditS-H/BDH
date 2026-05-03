"""
Interactive REPL for BDH-Claude Wrapper.

Provides a rich, stateful command-line interface for
conversational AI interactions with memory persistence.
"""

import sys
import os
import asyncio
from pathlib import Path
from typing import Optional, List

# Try to import readline for history support
try:
    import readline
    READLINE_AVAILABLE = True
except ImportError:
    READLINE_AVAILABLE = False

from claude_bdh_wrapper.core.state_manager import StateManager
from claude_bdh_wrapper.core.claude_client import ClaudeClient
from claude_bdh_wrapper.core.task_decomposer import TaskDecomposer
from claude_bdh_wrapper.core.verifier import Verifier
from claude_bdh_wrapper.core.concept_extractor import ConceptExtractor
from claude_bdh_wrapper.utils.config import Config
from claude_bdh_wrapper.utils.logger import setup_logger
from claude_bdh_wrapper.utils.code_executor import CodeExecutor, ExecutionPolicy


class REPLSession:
    """
    Interactive REPL session for BDH-Claude.
    
    Features:
    - Persistent state across commands
    - Command history
    - Special commands (e.g., /help, /clear, /graph)
    - Streaming output
    - Code execution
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
        '/verbose': 'Toggle verbose mode',
    }
    
    def __init__(
        self,
        config: Config,
        session_name: str = "repl",
        verbose: bool = False
    ):
        """
        Initialize the REPL session.
        
        Args:
            config: Configuration object
            session_name: Name for the session
            verbose: Enable verbose output
        """
        self.config = config
        self.verbose = verbose
        self.streaming = True
        self.last_response: Optional[str] = None
        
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
            self.print_info(f"Created new session: {session_name}")
        else:
            self.print_info(f"Resumed session: {existing.name}")
            self.print_info(f"  Interactions: {existing.interaction_count}")
            self.print_info(f"  Graph nodes: {self.state_manager.memory_graph.node_count}")
        
        # Initialize Claude client
        try:
            self.claude = ClaudeClient(
                api_key=config.api_key,
                model=config.model.model_name,
                max_tokens=config.model.max_tokens,
                temperature=config.model.temperature
            )
        except Exception as e:
            self.print_error(f"Failed to initialize Claude: {e}")
            self.claude = None
        
        # Initialize components
        self.decomposer = TaskDecomposer(claude_client=self.claude)
        self.executor = CodeExecutor(
            timeout=config.execution_timeout,
            working_dir=config.data_dir,
            policy=ExecutionPolicy(allow_network=config.execution_allow_network),
        )
        self.verifier = Verifier(claude_client=self.claude, code_executor=self.executor)
        self.extractor = ConceptExtractor(claude_client=self.claude)
        
        # Command history
        self.history: List[str] = []
        
        # Setup readline history
        if READLINE_AVAILABLE:
            history_file = config.data_dir / ".bdh_history"
            try:
                readline.read_history_file(str(history_file))
            except FileNotFoundError:
                pass
            readline.set_history_length(1000)
    
    def print_info(self, message: str):
        """Print info message."""
        print(f"\033[36m{message}\033[0m")
    
    def print_error(self, message: str):
        """Print error message."""
        print(f"\033[31m{message}\033[0m")
    
    def print_success(self, message: str):
        """Print success message."""
        print(f"\033[32m{message}\033[0m")
    
    def print_warning(self, message: str):
        """Print warning message."""
        print(f"\033[33m{message}\033[0m")
    
    def print_help(self):
        """Print help message."""
        print("\n🐉 BDH-Claude REPL Help\n")
        print("Special Commands:")
        for cmd, desc in self.SPECIAL_COMMANDS.items():
            print(f"  {cmd:12} - {desc}")
        print("\nJust type your question or command for AI assistance.")
        print("The system maintains memory across interactions.\n")
    
    def handle_special_command(self, command: str) -> bool:
        """
        Handle a special command.
        
        Returns:
            True if should continue REPL, False if should exit
        """
        cmd = command.lower().strip()
        
        if cmd in ('/quit', '/exit'):
            self.save_state()
            return False
        
        elif cmd == '/help':
            self.print_help()
        
        elif cmd == '/clear':
            self.claude.clear_history() if self.claude else None
            self.state_manager.memory_graph.clear()
            self.print_success("Cleared conversation history and graph.")
        
        elif cmd == '/graph':
            summary = self.state_manager.memory_graph.get_summary()
            print(f"\n{summary}\n")
        
        elif cmd == '/stats':
            self.print_stats()
        
        elif cmd == '/save':
            self.save_state()
            self.print_success("State saved.")
        
        elif cmd == '/history':
            if self.history:
                print("\nRecent commands:")
                for i, h in enumerate(self.history[-10:], 1):
                    print(f"  {i}. {h[:60]}{'...' if len(h) > 60 else ''}")
                print()
            else:
                print("No command history.")
        
        elif cmd == '/exec':
            if self.last_response:
                self.execute_code_in_response(self.last_response)
            else:
                self.print_warning("No previous response to execute.")
        
        elif cmd == '/verify':
            if self.last_response:
                self.verify_response(self.last_response)
            else:
                self.print_warning("No previous response to verify.")
        
        elif cmd == '/context':
            context = self.state_manager.get_context_summary()
            print(f"\n{context}\n")
        
        elif cmd == '/sessions':
            sessions = self.state_manager.list_sessions()
            if sessions:
                print("\nSessions:")
                for s in sessions:
                    marker = "→" if s.session_id == (self.state_manager.current_session.session_id if self.state_manager.current_session else "") else " "
                    print(f"  {marker} {s.name} ({s.session_id[:8]}...) - {s.interaction_count} interactions")
                print()
            else:
                print("No sessions found.")
        
        elif cmd == '/new':
            self.state_manager.create_session(name="repl_new")
            self.print_success("Started new session.")
        
        elif cmd == '/stream':
            self.streaming = not self.streaming
            self.print_info(f"Streaming: {'ON' if self.streaming else 'OFF'}")
        
        elif cmd == '/verbose':
            self.verbose = not self.verbose
            self.print_info(f"Verbose: {'ON' if self.verbose else 'OFF'}")
        
        else:
            self.print_warning(f"Unknown command: {command}")
            self.print_info("Type /help for available commands.")
        
        return True
    
    def process_input(self, user_input: str) -> bool:
        """
        Process user input.
        
        Returns:
            True if should continue REPL, False if should exit
        """
        user_input = user_input.strip()
        
        if not user_input:
            return True
        
        # Check for special commands
        if user_input.startswith('/'):
            return self.handle_special_command(user_input)
        
        # Add to history
        self.history.append(user_input)
        
        if not self.claude:
            self.print_error("Claude client not initialized. Check your API key.")
            return True
        
        # Get context
        context = self.state_manager.get_context_summary(query=user_input)
        
        # Process with Claude
        try:
            if self.streaming:
                print("\n\033[32m", end="")  # Green for AI response
                if self.config.async_streaming:
                    response = asyncio.run(self._collect_async_stream(user_input, context))
                else:
                    response = self._collect_sync_stream(user_input, context)
                print("\033[0m\n")  # Reset color
            else:
                print("\n⏳ Processing...", end="\r")
                api_response = self.claude.call(user_input, context)
                if not api_response.success:
                    self.print_error(f"Error: {api_response.error}")
                    return True
                response = api_response.content
                print(f"\033[32m{response}\033[0m\n")
            
            self.last_response = response
            
            # Extract concepts and update graph
            if self.config.extract_concepts:
                extraction = self.extractor.extract(response, context)
                self.state_manager.memory_graph.update_from_concepts(
                    [c.text for c in extraction.concepts],
                    [(r.source, r.target, r.relation_type) for r in extraction.relations],
                    context_node=user_input[:30]
                )
                if self.verbose:
                    self.print_info(f"Extracted {len(extraction.concepts)} concepts")
            
            # Record interaction
            self.state_manager.record_interaction(
                command=user_input,
                response=response
            )
            
        except KeyboardInterrupt:
            print("\n\033[0m")  # Reset color
            self.print_warning("Interrupted.")
        except Exception as e:
            self.print_error(f"Error: {e}")
            if self.verbose:
                import traceback
                traceback.print_exc()
        
        return True

    async def _collect_async_stream(self, prompt: str, context: str) -> str:
        parts = []
        async for chunk in self.claude.astream(prompt, context):
            print(chunk, end="", flush=True)
            parts.append(chunk)
        return "".join(parts)

    def _collect_sync_stream(self, prompt: str, context: str) -> str:
        parts = []
        for chunk in self.claude.stream(prompt, context):
            print(chunk, end="", flush=True)
            parts.append(chunk)
        return "".join(parts)
    
    def execute_code_in_response(self, response: str):
        """Execute code blocks in the response."""
        code_blocks = self.executor.extract_code_blocks(response)
        
        if not code_blocks:
            self.print_warning("No code blocks found in the last response.")
            return
        
        for i, (lang, code) in enumerate(code_blocks, 1):
            print(f"\n📋 Executing code block {i} ({lang})...")
            print("-" * 40)
            print(code[:200] + ("..." if len(code) > 200 else ""))
            print("-" * 40)
            
            # Confirm execution
            confirm = input("Execute? [y/N] ").strip().lower()
            if confirm != 'y':
                continue
            
            result = self.executor.execute(code, lang)
            
            if result.success:
                self.print_success(f"✅ Execution successful ({result.execution_time:.2f}s)")
                if result.output:
                    print(f"\nOutput:\n{result.output}")
            else:
                self.print_error(f"❌ Execution failed")
                print(f"\nError:\n{result.error}")
    
    def verify_response(self, response: str):
        """Verify the last response."""
        if not self.verifier.use_claude:
            self.print_warning("Verifier not available (no Claude client).")
            result = self.verifier.verify(response)
        else:
            print("⏳ Verifying...", end="\r")
            result = self.verifier.verify(response)
        
        print(self.verifier.get_summary(result))
    
    def print_stats(self):
        """Print session statistics."""
        print("\n📊 Session Statistics\n")
        
        session = self.state_manager.current_session
        if session:
            print(f"Session: {session.name}")
            print(f"  ID: {session.session_id[:16]}...")
            print(f"  Created: {session.created_at}")
            print(f"  Interactions: {session.interaction_count}")
        
        graph = self.state_manager.memory_graph
        print(f"\nMemory Graph:")
        print(f"  Nodes: {graph.node_count}")
        print(f"  Edges: {graph.edge_count}")
        stats = graph.get_stats()
        print(f"  Total updates: {stats['total_updates']}")
        
        if self.claude:
            api_stats = self.claude.get_stats()
            print(f"\nAPI Usage:")
            print(f"  Calls: {api_stats['total_calls']}")
            print(f"  Input tokens: {api_stats['total_input_tokens']}")
            print(f"  Output tokens: {api_stats['total_output_tokens']}")
            print(f"  Est. cost: ${api_stats.get('estimated_cost', 0):.4f}")
        
        print()
    
    def save_state(self):
        """Save current state."""
        try:
            self.state_manager.save_state()
            if READLINE_AVAILABLE:
                history_file = self.config.data_dir / ".bdh_history"
                readline.write_history_file(str(history_file))
        except Exception as e:
            self.print_error(f"Error saving state: {e}")
    
    def run(self):
        """Run the REPL loop."""
        print("\n" + "=" * 50)
        print("  🐉 BDH-Claude Interactive REPL")
        print("  Type /help for commands, /quit to exit")
        print("=" * 50 + "\n")
        
        try:
            while True:
                try:
                    # Get input
                    user_input = input("\033[1m❯\033[0m ")
                    
                    # Process
                    should_continue = self.process_input(user_input)
                    
                    if not should_continue:
                        break
                        
                except EOFError:
                    print()
                    break
                except KeyboardInterrupt:
                    print("\n")
                    self.print_info("Use /quit to exit")
                    
        finally:
            self.save_state()
            print("\n👋 Goodbye!\n")


def interactive_repl(
    config: Config,
    session_name: str = "repl",
    verbose: bool = False
):
    """
    Start an interactive REPL session.
    
    Args:
        config: Configuration object
        session_name: Name for the session
        verbose: Enable verbose output
    """
    session = REPLSession(config, session_name, verbose)
    session.run()
