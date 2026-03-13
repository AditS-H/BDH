"""
Enhanced input prompt with autocomplete.
"""

from typing import List, Optional
from prompt_toolkit import PromptSession
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.styles import Style


class CommandCompleter(Completer):
    """Auto-completer for slash commands."""
    
    COMMANDS = {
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
    
    def get_completions(self, document, complete_event):
        """Get completions for the current text."""
        text = document.text_before_cursor.lower()
        
        if text.startswith('/'):
            for command, description in self.COMMANDS.items():
                if command.startswith(text):
                    yield Completion(
                        command,
                        start_position=-len(text),
                        display=command,
                        display_meta=description,
                    )


# Custom style for prompt
prompt_style = Style.from_dict({
    'prompt': 'bold cyan',
    'input': 'white',
})


def create_input_session() -> PromptSession:
    """Create a prompt session with autocomplete."""
    
    # Key bindings
    kb = KeyBindings()
    
    @kb.add('c-c')
    def _(event):
        """Handle Ctrl+C."""
        event.app.exit()
    
    session = PromptSession(
        completer=CommandCompleter(),
        style=prompt_style,
        multiline=False,
        enable_history_search=True,
        complete_while_typing=True,
        key_bindings=kb,
    )
    
    return session


def get_user_input(session: PromptSession, prompt: str = "💬 ") -> Optional[str]:
    """Get user input with autocomplete."""
    try:
        return session.prompt(prompt)
    except (EOFError, KeyboardInterrupt):
        return None
