"""Quick diagnostic - run this to find exactly where it freezes"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

print("Step 1: Imports OK")

from claude_bdh_wrapper.utils.config import get_config
print("Step 2: Config imported")

config = get_config()
print(f"Step 3: Config loaded. API key set: {bool(config.api_key)}")

from claude_bdh_wrapper.utils.logger import setup_logger
logger = setup_logger("test", verbose=False)
print("Step 4: Logger OK")

from claude_bdh_wrapper.core.state_manager import StateManager
db_path = config.data_dir / config.state.db_file
sm = StateManager(db_path=str(db_path))
print("Step 5: StateManager OK")

existing = sm.load_latest_session()
print(f"Step 6: Session loaded: {existing}")

from claude_bdh_wrapper.core.claude_client import ClaudeClient
try:
    claude = ClaudeClient(api_key=config.api_key)
    print("Step 7: ClaudeClient OK")
except Exception as e:
    print(f"Step 7: ClaudeClient FAILED: {e}")
    claude = None

print("\nAll init steps complete! The REPL should work.")
print("If you see this, the freeze is in the input() prompt rendering.")
print("Try typing something and pressing Enter in the REPL.")