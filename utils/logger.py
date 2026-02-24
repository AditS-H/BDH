"""
Logging utilities for BDH-Claude Wrapper.

Provides structured logging with different levels and output formats.
"""

import logging
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional
from functools import lru_cache


class ColoredFormatter(logging.Formatter):
    """Custom formatter with colored output for terminal."""
    
    COLORS = {
        'DEBUG': '\033[36m',     # Cyan
        'INFO': '\033[32m',      # Green
        'WARNING': '\033[33m',   # Yellow
        'ERROR': '\033[31m',     # Red
        'CRITICAL': '\033[35m',  # Magenta
        'RESET': '\033[0m'       # Reset
    }
    
    def format(self, record):
        """Format log record with colors."""
        color = self.COLORS.get(record.levelname, self.COLORS['RESET'])
        reset = self.COLORS['RESET']
        
        # Add color to levelname
        record.levelname = f"{color}{record.levelname}{reset}"
        
        return super().format(record)


class BDHLogger:
    """
    Custom logger for BDH-Claude wrapper.
    
    Provides structured logging with session tracking and metrics.
    """
    
    def __init__(self, name: str, log_dir: Optional[Path] = None, verbose: bool = False):
        """
        Initialize the logger.
        
        Args:
            name: Logger name
            log_dir: Directory for log files
            verbose: Enable verbose output
        """
        self.logger = logging.getLogger(name)
        self.logger.setLevel(logging.DEBUG if verbose else logging.INFO)
        self.log_dir = log_dir
        self.session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Clear existing handlers
        self.logger.handlers.clear()
        
        # Console handler
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
        console_formatter = ColoredFormatter(
            '%(asctime)s | %(levelname)s | %(message)s',
            datefmt='%H:%M:%S'
        )
        console_handler.setFormatter(console_formatter)
        self.logger.addHandler(console_handler)
        
        # File handler (if log_dir provided)
        if log_dir:
            log_dir.mkdir(parents=True, exist_ok=True)
            log_file = log_dir / f"bdh_{self.session_id}.log"
            file_handler = logging.FileHandler(log_file, encoding='utf-8')
            file_handler.setLevel(logging.DEBUG)
            file_formatter = logging.Formatter(
                '%(asctime)s | %(levelname)s | %(name)s | %(message)s',
                datefmt='%Y-%m-%d %H:%M:%S'
            )
            file_handler.setFormatter(file_formatter)
            self.logger.addHandler(file_handler)
        
        # Metrics tracking
        self.metrics = {
            'api_calls': 0,
            'tokens_used': 0,
            'tasks_completed': 0,
            'verifications': 0,
            'hallucinations_detected': 0,
            'graph_updates': 0
        }
    
    def debug(self, message: str, **kwargs):
        """Log debug message."""
        self.logger.debug(self._format_message(message, kwargs))
    
    def info(self, message: str, **kwargs):
        """Log info message."""
        self.logger.info(self._format_message(message, kwargs))
    
    def warning(self, message: str, **kwargs):
        """Log warning message."""
        self.logger.warning(self._format_message(message, kwargs))
    
    def error(self, message: str, **kwargs):
        """Log error message."""
        self.logger.error(self._format_message(message, kwargs))
    
    def critical(self, message: str, **kwargs):
        """Log critical message."""
        self.logger.critical(self._format_message(message, kwargs))
    
    def _format_message(self, message: str, extra: dict) -> str:
        """Format message with extra context."""
        if extra:
            extra_str = " | ".join(f"{k}={v}" for k, v in extra.items())
            return f"{message} | {extra_str}"
        return message
    
    def log_api_call(self, model: str, tokens: int):
        """Log an API call with metrics."""
        self.metrics['api_calls'] += 1
        self.metrics['tokens_used'] += tokens
        self.debug(f"API call to {model}", tokens=tokens, total_calls=self.metrics['api_calls'])
    
    def log_task_completion(self, task: str):
        """Log task completion."""
        self.metrics['tasks_completed'] += 1
        self.info(f"Task completed: {task}", total_tasks=self.metrics['tasks_completed'])
    
    def log_verification(self, passed: bool, issues: int = 0):
        """Log verification result."""
        self.metrics['verifications'] += 1
        if not passed:
            self.metrics['hallucinations_detected'] += issues
        self.debug(f"Verification {'passed' if passed else 'failed'}", issues=issues)
    
    def log_graph_update(self, nodes_added: int, edges_added: int):
        """Log graph update."""
        self.metrics['graph_updates'] += 1
        self.debug(f"Graph updated", nodes_added=nodes_added, edges_added=edges_added)
    
    def get_metrics(self) -> dict:
        """Get current metrics."""
        return self.metrics.copy()
    
    def print_summary(self):
        """Print session summary."""
        self.info("=" * 50)
        self.info("Session Summary")
        self.info("=" * 50)
        for key, value in self.metrics.items():
            self.info(f"  {key.replace('_', ' ').title()}: {value}")
        self.info("=" * 50)


# Global logger instance
_loggers: dict = {}


def setup_logger(
    name: str = "bdh",
    log_dir: Optional[Path] = None,
    verbose: bool = False
) -> BDHLogger:
    """
    Setup and return a logger instance.
    
    Args:
        name: Logger name
        log_dir: Directory for log files
        verbose: Enable verbose output
        
    Returns:
        BDHLogger instance
    """
    global _loggers
    
    if name not in _loggers:
        _loggers[name] = BDHLogger(name, log_dir, verbose)
    
    return _loggers[name]


def get_logger(name: str = "bdh") -> BDHLogger:
    """
    Get an existing logger or create a new one.
    
    Args:
        name: Logger name
        
    Returns:
        BDHLogger instance
    """
    global _loggers
    
    if name not in _loggers:
        return setup_logger(name)
    
    return _loggers[name]
