"""
Main CLI interface for BDH-Claude Wrapper.

Provides command-line access to the BDH-enhanced Claude system
with state management, task decomposition, and verification.
"""

import sys
import os
import json
import time
import asyncio
from pathlib import Path
from typing import Optional

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

try:
    import click
except ImportError:
    print("Click not installed. Run: pip install click")
    sys.exit(1)

from claude_bdh_wrapper.core.memory_graph import MemoryGraph
from claude_bdh_wrapper.core.state_manager import StateManager
from claude_bdh_wrapper.core.claude_client import ClaudeClient
from claude_bdh_wrapper.core.task_decomposer import TaskDecomposer, TaskStatus
from claude_bdh_wrapper.core.verifier import Verifier
from claude_bdh_wrapper.core.concept_extractor import ConceptExtractor
from claude_bdh_wrapper.core.repo_ingestor import RepoIngestor
from claude_bdh_wrapper.utils.config import Config, get_config
from claude_bdh_wrapper.utils.logger import setup_logger, get_logger
from claude_bdh_wrapper.utils.code_executor import CodeExecutor, ExecutionPolicy


class BDHEngine:
    """
    Main engine that orchestrates all BDH components.
    
    This is the core runtime that:
    - Manages state across interactions
    - Decomposes complex tasks
    - Executes subtasks with Claude
    - Verifies outputs
    - Updates the memory graph
    """
    
    def __init__(
        self,
        config: Optional[Config] = None,
        session_name: str = "default",
        verbose: bool = False
    ):
        """
        Initialize the BDH engine.
        
        Args:
            config: Configuration object
            session_name: Name for the session
            verbose: Enable verbose output
        """
        self.config = config or get_config()
        self.verbose = verbose or self.config.verbose
        
        # Setup logging
        log_dir = self.config.logs_dir if self.config.debug else None
        self.logger = setup_logger("bdh", log_dir, self.verbose)
        
        # Initialize state manager
        db_path = self.config.data_dir / self.config.state.db_file
        self.state_manager = StateManager(
            db_path=str(db_path),
            auto_save=self.config.state.auto_save,
            max_history=self.config.state.max_history
        )
        
        # Initialize or load session
        existing = self.state_manager.load_latest_session()
        if existing is None:
            self.state_manager.create_session(name=session_name)
            self.logger.info(f"Created new session: {session_name}")
        else:
            self.logger.info(f"Loaded session: {existing.name}")
        
        # Initialize Claude client
        try:
            self.claude = ClaudeClient(
                api_key=self.config.api_key,
                model=self.config.model.model_name,
                max_tokens=self.config.model.max_tokens,
                temperature=self.config.model.temperature
            )
        except Exception as e:
            self.logger.error(f"Failed to initialize Claude client: {e}")
            self.claude = None
        
        # Initialize other components
        self.decomposer = TaskDecomposer(
            claude_client=self.claude,
            use_claude=self.config.decompose_tasks and self.claude is not None
        )
        
        self.executor = CodeExecutor(
            timeout=self.config.execution_timeout,
            working_dir=self.config.data_dir,
            policy=ExecutionPolicy(allow_network=self.config.execution_allow_network),
        )

        self.verifier = Verifier(
            claude_client=self.claude,
            use_claude=self.config.verify_outputs and self.claude is not None,
            code_executor=self.executor,
        )

        self.extractor = ConceptExtractor(
            claude_client=self.claude,
            use_claude=self.config.extract_concepts and self.claude is not None
        )

    def process_command(
        self,
        command: str,
        stream: bool = False,
        execute_code: bool = False
    ) -> str:
        """
        Process a user command through the BDH pipeline.
        
        Args:
            command: User's command/query
            stream: Stream output as it's generated
            execute_code: Execute any generated code
            
        Returns:
            Final response string
        """
        if not self.claude:
            return "Error: Claude client not initialized. Check your API key."
        
        start_time = time.time()
        self.logger.info(f"Processing command: {command[:50]}...")
        
        # Get context from state
        context = self.state_manager.get_context_summary(query=command)
        
        # Decompose if complex
        if self.config.decompose_tasks:
            decomposition = self.decomposer.decompose(command, context)
            self.logger.info(f"Decomposed into {len(decomposition.subtasks)} subtasks")
            
            if len(decomposition.subtasks) > 1:
                return self._process_decomposed(
                    decomposition, context, stream, execute_code
                )
        
        # Simple command - direct processing
        return self._process_single(command, context, stream, execute_code)

    async def _collect_async_stream(self, prompt: str, context: str) -> str:
        """Collect async stream response while printing chunks live."""
        parts = []
        async for chunk in self.claude.astream(prompt, context):
            print(chunk, end="", flush=True)
            parts.append(chunk)
        print()
        return "".join(parts)

    def _collect_stream(self, prompt: str, context: str) -> str:
        """Collect streaming response using configured sync/async path."""
        if self.config.async_streaming:
            return asyncio.run(self._collect_async_stream(prompt, context))

        parts = []
        for chunk in self.claude.stream(prompt, context):
            print(chunk, end="", flush=True)
            parts.append(chunk)
        print()
        return "".join(parts)
    
    def _process_single(
        self,
        command: str,
        context: str,
        stream: bool,
        execute_code: bool
    ) -> str:
        """Process a single command."""
        if stream:
            output = self._collect_stream(command, context)
        else:
            response = self.claude.call(command, context)
            if not response.success:
                return f"Error: {response.error}"
            output = response.content
            self.logger.log_api_call(response.model, response.total_tokens)
        
        # Verify output
        if self.config.verify_outputs:
            verification = self.verifier.verify(output, command, context)
            if not verification.passed:
                self.logger.log_verification(False, len(verification.issues))
                output += f"\n\n⚠️ Verification: {verification.status.value}"
                for issue in verification.issues[:3]:
                    output += f"\n  - [{issue.severity}] {issue.description}"
        
        # Extract concepts and update graph
        if self.config.extract_concepts:
            extraction = self.extractor.extract(output, context)
            self.state_manager.memory_graph.update_from_concepts(
                [c.text for c in extraction.concepts],
                [(r.source, r.target, r.relation_type) for r in extraction.relations],
                context_node=command[:50]
            )
            self.logger.log_graph_update(
                len(extraction.concepts),
                len(extraction.relations)
            )
        
        # Execute code if requested
        if execute_code:
            code_blocks = self.executor.extract_code_blocks(output)
            for lang, code in code_blocks:
                result = self.executor.execute(code, lang)
                if result.success:
                    output += f"\n\n📋 Execution Result ({lang}):\n{result.output}"
                else:
                    output += f"\n\n❌ Execution Error ({lang}):\n{result.error}"
        
        # Record interaction
        self.state_manager.record_interaction(
            command=command,
            response=output,
            verified=self.config.verify_outputs
        )
        
        return output
    
    def _process_decomposed(
        self,
        decomposition,
        context: str,
        stream: bool,
        execute_code: bool
    ) -> str:
        """Process a decomposed task."""
        output_parts = []
        output_parts.append(f"🔄 Task decomposed into {len(decomposition.subtasks)} subtasks:\n")
        
        for task in decomposition.subtasks:
            output_parts.append(f"  {task.id}. {task.title}")
        output_parts.append("\n")
        
        # Process each subtask
        while not decomposition.is_complete():
            next_task = decomposition.get_next_runnable()
            if not next_task:
                break
            
            self.decomposer.update_task_status(
                decomposition, next_task.id, TaskStatus.IN_PROGRESS
            )
            
            output_parts.append(f"\n📌 [{next_task.id}/{len(decomposition.subtasks)}] {next_task.title}\n")
            output_parts.append("-" * 40 + "\n")
            
            # Process subtask
            task_context = self.state_manager.get_context_summary(query=next_task.title)
            task_prompt = f"Task: {next_task.title}\nDescription: {next_task.description}\n\nPrevious context:\n{task_context}\n\nWorking notes:\n{context[-3000:]}"
            
            try:
                if stream:
                    task_output = self._collect_stream(task_prompt, task_context)
                else:
                    response = self.claude.call(task_prompt, task_context)
                    if not response.success:
                        task_output = f"Error: {response.error}"
                        self.decomposer.update_task_status(
                            decomposition, next_task.id, TaskStatus.FAILED,
                            error=response.error
                        )
                        continue
                    task_output = response.content
                
                output_parts.append(task_output)
                output_parts.append("\n")
                
                self.decomposer.update_task_status(
                    decomposition, next_task.id, TaskStatus.COMPLETED,
                    output=task_output[:500]
                )
                
                # Update context with this task's output
                context += f"\n\nCompleted {next_task.title}:\n{task_output[:1000]}"
                
            except Exception as e:
                self.decomposer.update_task_status(
                    decomposition, next_task.id, TaskStatus.FAILED,
                    error=str(e)
                )
                output_parts.append(f"Error: {e}\n")
        
        # Summary
        completed, total = decomposition.get_progress()
        output_parts.append(f"\n✅ Completed {completed}/{total} subtasks")
        
        full_output = "".join(output_parts)
        
        # Record interaction
        self.state_manager.record_interaction(
            command=decomposition.original_command,
            response=full_output,
            subtasks=[t.title for t in decomposition.subtasks],
            verified=False
        )
        
        return full_output
    
    def get_stats(self) -> dict:
        """Get engine statistics."""
        stats = {
            "session": self.state_manager.current_session.to_dict() if self.state_manager.current_session else None,
            "graph": self.state_manager.memory_graph.get_stats(),
            "api": self.claude.get_stats() if self.claude else {}
        }
        return stats
    
    def close(self):
        """Close the engine and save state."""
        self.state_manager.close()
        self.logger.print_summary()


# CLI Commands

@click.group(invoke_without_command=True)
@click.option('--verbose', '-v', is_flag=True, help='Enable verbose output')
@click.option('--config', '-c', type=click.Path(), help='Path to config file')
@click.pass_context
def main(ctx, verbose, config):
    """
    BDH-Claude Wrapper - Stateful, Hallucination-Resistant AI Assistant
    
    A wrapper around Claude that adds persistent memory, task decomposition,
    and output verification inspired by Baby Dragon Hatchling architecture.
    """
    ctx.ensure_object(dict)
    
    # Load config
    if config:
        cfg = Config.from_file(Path(config))
    else:
        cfg = get_config()
    
    cfg.verbose = verbose
    ctx.obj['config'] = cfg
    ctx.obj['verbose'] = verbose
    
    # If no command, show help or start REPL
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@main.command()
@click.argument('command', nargs=-1, required=True)
@click.option('--stream', '-s', is_flag=True, help='Stream output')
@click.option('--execute', '-x', is_flag=True, help='Execute code in output')
@click.option('--no-verify', is_flag=True, help='Skip verification')
@click.option('--no-decompose', is_flag=True, help='Skip task decomposition')
@click.pass_context
def run(ctx, command, stream, execute, no_verify, no_decompose):
    """
    Run a command through the BDH engine.
    
    Example: bdh run "make me a simple Python web server"
    """
    config = ctx.obj['config']
    
    if no_verify:
        config.verify_outputs = False
    if no_decompose:
        config.decompose_tasks = False
    
    command_str = " ".join(command)
    
    try:
        engine = BDHEngine(config=config, verbose=ctx.obj['verbose'])
        result = engine.process_command(command_str, stream=stream, execute_code=execute)
        
        if not stream:
            click.echo(result)
        
        engine.close()
        
    except KeyboardInterrupt:
        click.echo("\nInterrupted.")
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        if ctx.obj['verbose']:
            import traceback
            traceback.print_exc()


@main.command(name='ingest-repo')
@click.argument('source', required=True)
@click.option('--clone-root', type=click.Path(file_okay=False, path_type=Path), default=None,
              help='Directory where git repositories are cloned')
@click.option('--max-files', type=int, default=800, show_default=True, help='Maximum files to ingest')
@click.option('--max-file-size', type=int, default=250000, show_default=True,
              help='Skip files larger than this many bytes')
@click.option('--max-chars', type=int, default=60000, show_default=True,
              help='Max characters read per file')
@click.option('--use-claude/--no-claude', default=False, show_default=True,
              help='Use Claude-assisted extraction while ingesting')
@click.pass_context
def ingest_repo(ctx, source, clone_root, max_files, max_file_size, max_chars, use_claude):
    """
    Ingest a repository into BDH memory graph.

    SOURCE can be a local path or a git URL.
    """
    config = ctx.obj['config']
    clone_root = clone_root or (config.data_dir / "repos")

    db_path = config.data_dir / config.state.db_file
    state_manager = StateManager(
        db_path=str(db_path),
        auto_save=config.state.auto_save,
        max_history=config.state.max_history,
    )

    try:
        if state_manager.load_latest_session() is None:
            state_manager.create_session(name="repo_ingestion")

        claude_client = None
        if use_claude:
            if not config.api_key:
                click.echo("Warning: API key missing; falling back to non-Claude extraction.", err=True)
            else:
                try:
                    claude_client = ClaudeClient(
                        api_key=config.api_key,
                        model=config.model.model_name,
                        max_tokens=config.model.max_tokens,
                        temperature=config.model.temperature,
                    )
                except Exception as error:
                    click.echo(
                        f"Warning: Claude extractor unavailable ({error}); using local extraction only.",
                        err=True,
                    )

        extractor = ConceptExtractor(
            claude_client=claude_client,
            use_claude=bool(claude_client),
        )
        ingestor = RepoIngestor(state_manager=state_manager, extractor=extractor)

        result = ingestor.ingest(
            source=source,
            clone_root=clone_root,
            max_files=max_files,
            max_file_size=max_file_size,
            max_chars_per_file=max_chars,
        )

        click.echo(result.summary())
        if result.errors:
            click.echo("Ingestion completed with some file-level errors.", err=True)
    except Exception as error:
        click.echo(f"Error: {error}", err=True)
        if ctx.obj['verbose']:
            import traceback
            traceback.print_exc()
    finally:
        state_manager.close()


@main.command()
@click.option('--session', '-s', help='Session name')
@click.option('--classic', is_flag=True, help='Use classic REPL interface')
@click.pass_context
def repl(ctx, session, classic):
    """
    Start an interactive REPL session (enhanced by default).
    
    Provides a persistent, stateful conversation with the AI.
    Use --classic for the original REPL interface.
    """
    config = ctx.obj['config']
    session_name = session or "repl"
    
    try:
        if classic:
            # Use original REPL
            from .repl import interactive_repl
            interactive_repl(config, session_name, ctx.obj['verbose'])
        else:
            # Use enhanced chat UI
            try:
                from claude_bdh_wrapper.cli.chat_ui import run_enhanced_repl
                run_enhanced_repl(config, session_name, ctx.obj['verbose'])
            except ImportError:
                click.echo("Enhanced chat UI not available. Using classic REPL...")
                from .repl import interactive_repl
                interactive_repl(config, session_name, ctx.obj['verbose'])
    except KeyboardInterrupt:
        click.echo("\nGoodbye!")


@main.command()
@click.option('--session', '-s', help='Session name')
@click.pass_context
def chat(ctx, session):
    """
    Start the enhanced chat interface (same as repl).
    
    Provides a beautiful, chat-like terminal interface.
    """
    config = ctx.obj['config']
    session_name = session or "repl"
    
    try:
        from claude_bdh_wrapper.cli.chat_ui import run_enhanced_repl
        run_enhanced_repl(config, session_name, ctx.obj['verbose'])
    except ImportError as e:
        click.echo(f"Error: Enhanced chat UI not available. {e}")
        click.echo("Please install required packages: pip install rich prompt-toolkit yaspin pyfiglet")
        sys.exit(1)
    except KeyboardInterrupt:
        click.echo("\nGoodbye!")


@main.command()
@click.pass_context
def sessions(ctx):
    """List all sessions."""
    config = ctx.obj['config']
    db_path = config.data_dir / config.state.db_file
    
    state_manager = StateManager(str(db_path))
    sessions = state_manager.list_sessions()
    
    if not sessions:
        click.echo("No sessions found.")
        return
    
    click.echo(f"Found {len(sessions)} session(s):\n")
    for session in sessions:
        click.echo(f"  📁 {session.name}")
        click.echo(f"     ID: {session.session_id[:8]}...")
        click.echo(f"     Created: {session.created_at}")
        click.echo(f"     Interactions: {session.interaction_count}")
        click.echo()


@main.command()
@click.argument('session_id')
@click.pass_context
def load(ctx, session_id):
    """Load a specific session by ID (partial match supported)."""
    config = ctx.obj['config']
    db_path = config.data_dir / config.state.db_file
    
    state_manager = StateManager(str(db_path))
    sessions = state_manager.list_sessions()
    
    # Find matching session
    matching = [s for s in sessions if s.session_id.startswith(session_id)]
    
    if not matching:
        click.echo(f"No session found matching '{session_id}'")
        return
    
    if len(matching) > 1:
        click.echo(f"Multiple sessions match. Please be more specific:")
        for s in matching:
            click.echo(f"  {s.session_id[:12]}... ({s.name})")
        return
    
    session = matching[0]
    state_manager.load_session(session.session_id)
    
    click.echo(f"Loaded session: {session.name}")
    click.echo(f"Interactions: {session.interaction_count}")
    click.echo(f"Graph nodes: {state_manager.memory_graph.node_count}")


@main.command()
@click.pass_context
def stats(ctx):
    """Show current statistics."""
    config = ctx.obj['config']
    
    try:
        engine = BDHEngine(config=config, verbose=ctx.obj['verbose'])
        stats = engine.get_stats()
        
        click.echo("📊 BDH Engine Statistics\n")
        
        if stats['session']:
            click.echo("Session:")
            click.echo(f"  Name: {stats['session']['name']}")
            click.echo(f"  Interactions: {stats['session']['interaction_count']}")
        
        click.echo("\nMemory Graph:")
        click.echo(f"  Nodes: {stats['graph']['node_count']}")
        click.echo(f"  Edges: {stats['graph']['edge_count']}")
        click.echo(f"  Density: {stats['graph']['density']:.4f}")
        
        if stats['api']:
            click.echo("\nAPI Usage:")
            click.echo(f"  Calls: {stats['api']['total_calls']}")
            click.echo(f"  Tokens: {stats['api']['total_input_tokens'] + stats['api']['total_output_tokens']}")
            click.echo(f"  Est. Cost: ${stats['api'].get('estimated_cost', 0):.4f}")
        
        engine.close()
        
    except Exception as e:
        click.echo(f"Error: {e}", err=True)


@main.command()
@click.option('--format', '-f', type=click.Choice(['json', 'text']), default='text')
@click.pass_context
def graph(ctx, format):
    """Show the memory graph."""
    config = ctx.obj['config']
    db_path = config.data_dir / config.state.db_file
    
    state_manager = StateManager(str(db_path))
    state_manager.load_latest_session()
    
    if format == 'json':
        click.echo(state_manager.memory_graph.to_json())
    else:
        click.echo(state_manager.memory_graph.get_summary())


@main.command()
@click.confirmation_option(prompt='Are you sure you want to clear all state?')
@click.pass_context
def clear(ctx):
    """Clear all state and start fresh."""
    config = ctx.obj['config']
    db_path = config.data_dir / config.state.db_file
    
    if db_path.exists():
        db_path.unlink()
        click.echo("State cleared.")
    else:
        click.echo("No state to clear.")


if __name__ == '__main__':
    main()
