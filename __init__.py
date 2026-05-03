"""
Claude BDH Wrapper - A Stateful, Hallucination-Resistant AI System

This package implements Baby Dragon Hatchling (BDH) principles on top of Claude API
to provide persistent state management, reduced hallucinations, and complex task handling.
"""

__version__ = "1.0.0"
__author__ = "BDH-Claude Wrapper"

from .core.memory_graph import MemoryGraph
from .core.state_manager import StateManager
from .core.claude_client import ClaudeClient
from .core.task_decomposer import TaskDecomposer
from .core.verifier import Verifier
from .core.concept_extractor import ConceptExtractor
from .core.repo_ingestor import RepoIngestor

__all__ = [
    "MemoryGraph",
    "StateManager", 
    "ClaudeClient",
    "TaskDecomposer",
    "Verifier",
    "ConceptExtractor",
    "RepoIngestor",
]
