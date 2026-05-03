"""
Configuration management for BDH-Claude Wrapper.

Handles environment variables, settings, and configuration loading.
"""

import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional, Dict, Any
import json


@dataclass
class ModelConfig:
    """Configuration for Claude model settings."""
    model_name: str = "claude-sonnet-4-20250514"
    max_tokens: int = 4096
    temperature: float = 0.7
    top_p: float = 0.95


@dataclass
class HebbianConfig:
    """Configuration for Hebbian plasticity simulation."""
    learning_rate: float = 0.05
    decay_rate: float = 0.01
    activation_threshold: float = 0.3
    max_nodes: int = 1000
    max_edges: int = 5000
    prune_threshold: float = 0.01


@dataclass
class StateConfig:
    """Configuration for state persistence."""
    db_file: str = "bdh_state.db"
    auto_save: bool = True
    save_interval: int = 1  # Save after every N interactions
    max_history: int = 100  # Max number of states to keep


@dataclass
class Config:
    """
    Main configuration class for the BDH-Claude wrapper.
    
    Loads settings from environment variables and config files.
    """
    # API Settings
    api_key: Optional[str] = None
    
    # Model Settings
    model: ModelConfig = field(default_factory=ModelConfig)
    
    # Hebbian Settings
    hebbian: HebbianConfig = field(default_factory=HebbianConfig)
    
    # State Settings
    state: StateConfig = field(default_factory=StateConfig)
    
    # Paths
    project_root: Path = field(default_factory=lambda: Path.cwd())
    data_dir: Path = field(default_factory=lambda: Path.cwd() / "data")
    logs_dir: Path = field(default_factory=lambda: Path.cwd() / "logs")
    
    # Behavior Settings
    verify_outputs: bool = True
    decompose_tasks: bool = True
    extract_concepts: bool = True
    async_streaming: bool = True
    execution_timeout: int = 30
    execution_allow_network: bool = False
    verbose: bool = False
    debug: bool = False
    
    def __post_init__(self):
        """Initialize after dataclass creation."""
        self._load_from_env()
        self._ensure_directories()
    
    def _load_from_env(self):
        """Load configuration from environment variables."""
        # Load from .env file if it exists
        env_file = self.project_root / ".env"
        if env_file.exists():
            self._parse_env_file(env_file)
        
        # API Key
        self.api_key = os.getenv("ANTHROPIC_API_KEY", self.api_key)
        
        # Model settings
        if os.getenv("BDH_MODEL_NAME"):
            self.model.model_name = os.getenv("BDH_MODEL_NAME")
        if os.getenv("BDH_MAX_TOKENS"):
            self.model.max_tokens = int(os.getenv("BDH_MAX_TOKENS"))
        if os.getenv("BDH_TEMPERATURE"):
            self.model.temperature = float(os.getenv("BDH_TEMPERATURE"))
            
        # Hebbian settings
        if os.getenv("BDH_LEARNING_RATE"):
            self.hebbian.learning_rate = float(os.getenv("BDH_LEARNING_RATE"))
        if os.getenv("BDH_DECAY_RATE"):
            self.hebbian.decay_rate = float(os.getenv("BDH_DECAY_RATE"))
            
        # State settings
        if os.getenv("BDH_DB_FILE"):
            self.state.db_file = os.getenv("BDH_DB_FILE")
            
        # Behavior settings
        if os.getenv("BDH_VERIFY_OUTPUTS"):
            self.verify_outputs = os.getenv("BDH_VERIFY_OUTPUTS").lower() == "true"
        if os.getenv("BDH_ASYNC_STREAMING"):
            self.async_streaming = os.getenv("BDH_ASYNC_STREAMING").lower() == "true"
        if os.getenv("BDH_EXEC_TIMEOUT"):
            self.execution_timeout = int(os.getenv("BDH_EXEC_TIMEOUT"))
        if os.getenv("BDH_EXEC_ALLOW_NETWORK"):
            self.execution_allow_network = os.getenv("BDH_EXEC_ALLOW_NETWORK").lower() == "true"
        if os.getenv("BDH_VERBOSE"):
            self.verbose = os.getenv("BDH_VERBOSE").lower() == "true"
        if os.getenv("BDH_DEBUG"):
            self.debug = os.getenv("BDH_DEBUG").lower() == "true"
    
    def _parse_env_file(self, env_file: Path):
        """Parse a .env file and set environment variables."""
        with open(env_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    key = key.strip()
                    value = value.strip().strip('"').strip("'")
                    os.environ.setdefault(key, value)
    
    def _ensure_directories(self):
        """Ensure required directories exist."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
    
    @classmethod
    def from_file(cls, config_path: Path) -> "Config":
        """Load configuration from a JSON file."""
        config = cls()
        if config_path.exists():
            with open(config_path, 'r') as f:
                data = json.load(f)
                config._update_from_dict(data)
        return config
    
    def _update_from_dict(self, data: Dict[str, Any]):
        """Update configuration from a dictionary."""
        if "model" in data:
            for key, value in data["model"].items():
                if hasattr(self.model, key):
                    setattr(self.model, key, value)
        
        if "hebbian" in data:
            for key, value in data["hebbian"].items():
                if hasattr(self.hebbian, key):
                    setattr(self.hebbian, key, value)
        
        if "state" in data:
            for key, value in data["state"].items():
                if hasattr(self.state, key):
                    setattr(self.state, key, value)
        
        for key in [
            "verify_outputs",
            "decompose_tasks",
            "extract_concepts",
            "async_streaming",
            "execution_timeout",
            "execution_allow_network",
            "verbose",
            "debug",
        ]:
            if key in data:
                setattr(self, key, data[key])
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary."""
        return {
            "model": {
                "model_name": self.model.model_name,
                "max_tokens": self.model.max_tokens,
                "temperature": self.model.temperature,
                "top_p": self.model.top_p
            },
            "hebbian": {
                "learning_rate": self.hebbian.learning_rate,
                "decay_rate": self.hebbian.decay_rate,
                "activation_threshold": self.hebbian.activation_threshold,
                "max_nodes": self.hebbian.max_nodes,
                "max_edges": self.hebbian.max_edges,
                "prune_threshold": self.hebbian.prune_threshold
            },
            "state": {
                "db_file": self.state.db_file,
                "auto_save": self.state.auto_save,
                "save_interval": self.state.save_interval,
                "max_history": self.state.max_history
            },
            "verify_outputs": self.verify_outputs,
            "decompose_tasks": self.decompose_tasks,
            "extract_concepts": self.extract_concepts,
            "async_streaming": self.async_streaming,
            "execution_timeout": self.execution_timeout,
            "execution_allow_network": self.execution_allow_network,
            "verbose": self.verbose,
            "debug": self.debug
        }
    
    def save(self, config_path: Path):
        """Save configuration to a JSON file."""
        with open(config_path, 'w') as f:
            json.dump(self.to_dict(), f, indent=2)
    
    def validate(self) -> bool:
        """Validate the configuration."""
        errors = []
        
        if not self.api_key:
            errors.append("ANTHROPIC_API_KEY is not set")
        
        if self.model.max_tokens < 1:
            errors.append("max_tokens must be positive")
        
        if not 0 <= self.model.temperature <= 2:
            errors.append("temperature must be between 0 and 2")
        
        if self.hebbian.learning_rate <= 0:
            errors.append("learning_rate must be positive")

        if self.execution_timeout < 1:
            errors.append("execution_timeout must be positive")
        
        if errors:
            raise ValueError(f"Configuration errors: {', '.join(errors)}")
        
        return True


# Global config instance
_config: Optional[Config] = None


def get_config() -> Config:
    """Get the global configuration instance."""
    global _config
    if _config is None:
        _config = Config()
    return _config


def set_config(config: Config):
    """Set the global configuration instance."""
    global _config
    _config = config
