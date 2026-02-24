"""
Task Decomposer for BDH-Claude Wrapper.

Breaks down complex commands into manageable subtasks
for systematic execution and tracking.
"""

import re
import json
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field
from enum import Enum


class TaskPriority(Enum):
    """Task priority levels."""
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


class TaskStatus(Enum):
    """Task execution status."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class Subtask:
    """A subtask derived from the main command."""
    id: int
    title: str
    description: str = ""
    priority: TaskPriority = TaskPriority.MEDIUM
    status: TaskStatus = TaskStatus.PENDING
    dependencies: List[int] = field(default_factory=list)
    estimated_complexity: str = "medium"  # low, medium, high
    output: Optional[str] = None
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "priority": self.priority.value,
            "status": self.status.value,
            "dependencies": self.dependencies,
            "estimated_complexity": self.estimated_complexity,
            "output": self.output,
            "error": self.error
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> "Subtask":
        return cls(
            id=data["id"],
            title=data["title"],
            description=data.get("description", ""),
            priority=TaskPriority(data.get("priority", 2)),
            status=TaskStatus(data.get("status", "pending")),
            dependencies=data.get("dependencies", []),
            estimated_complexity=data.get("estimated_complexity", "medium"),
            output=data.get("output"),
            error=data.get("error")
        )


@dataclass
class DecompositionResult:
    """Result of task decomposition."""
    original_command: str
    subtasks: List[Subtask]
    total_estimated_time: str = "unknown"
    complexity_score: float = 0.0
    requires_external_resources: bool = False
    warnings: List[str] = field(default_factory=list)
    
    def get_next_runnable(self) -> Optional[Subtask]:
        """Get the next subtask that can be executed."""
        completed_ids = {t.id for t in self.subtasks if t.status == TaskStatus.COMPLETED}
        
        for task in self.subtasks:
            if task.status == TaskStatus.PENDING:
                # Check if all dependencies are completed
                if all(dep in completed_ids for dep in task.dependencies):
                    return task
        
        return None
    
    def get_progress(self) -> Tuple[int, int]:
        """Get (completed, total) counts."""
        completed = sum(1 for t in self.subtasks if t.status == TaskStatus.COMPLETED)
        return completed, len(self.subtasks)
    
    def is_complete(self) -> bool:
        """Check if all subtasks are done."""
        return all(t.status in (TaskStatus.COMPLETED, TaskStatus.SKIPPED) for t in self.subtasks)


class TaskDecomposer:
    """
    Decomposes complex tasks into subtasks.
    
    Uses a combination of:
    - Pattern matching for common task types
    - Claude API for complex decomposition
    - Dependency analysis
    """
    
    # Common task patterns and their typical subtasks
    TASK_TEMPLATES = {
        "create_app": [
            ("Setup project structure", ["dependencies"]),
            ("Install dependencies", []),
            ("Create configuration files", []),
            ("Implement core functionality", []),
            ("Add error handling", []),
            ("Write tests", []),
            ("Create documentation", [])
        ],
        "create_os": [
            ("Research OS architecture options", []),
            ("Choose programming language and tools", ["research"]),
            ("Setup development environment", []),
            ("Design kernel architecture", []),
            ("Implement bootloader", []),
            ("Implement kernel core", []),
            ("Implement memory management", []),
            ("Implement process scheduler", []),
            ("Implement filesystem", []),
            ("Implement device drivers", []),
            ("Implement system calls", []),
            ("Create shell/CLI", []),
            ("Testing and debugging", []),
            ("Documentation", [])
        ],
        "build_api": [
            ("Define API requirements", []),
            ("Design API endpoints", []),
            ("Setup project and dependencies", []),
            ("Implement data models", []),
            ("Implement endpoints", []),
            ("Add authentication", []),
            ("Add validation", []),
            ("Write tests", []),
            ("Create documentation", [])
        ],
        "debug_code": [
            ("Understand the error", []),
            ("Reproduce the issue", []),
            ("Identify root cause", []),
            ("Implement fix", []),
            ("Test the fix", []),
            ("Verify no regressions", [])
        ],
        "refactor_code": [
            ("Analyze current code structure", []),
            ("Identify improvement areas", []),
            ("Plan refactoring approach", []),
            ("Implement changes incrementally", []),
            ("Test after each change", []),
            ("Update documentation", [])
        ]
    }
    
    # Keywords to detect task types
    TASK_KEYWORDS = {
        "create_app": ["create app", "build app", "make app", "develop app", "new app"],
        "create_os": ["create os", "build os", "make os", "operating system", "kernel"],
        "build_api": ["create api", "build api", "rest api", "graphql", "backend"],
        "debug_code": ["debug", "fix bug", "error", "not working", "broken"],
        "refactor_code": ["refactor", "clean up", "improve code", "optimize"]
    }
    
    def __init__(self, claude_client=None, use_claude: bool = True):
        """
        Initialize the task decomposer.
        
        Args:
            claude_client: Optional Claude client for complex decomposition
            use_claude: Whether to use Claude for decomposition
        """
        self.claude_client = claude_client
        self.use_claude = use_claude and claude_client is not None
    
    def decompose(
        self,
        command: str,
        context: Optional[str] = None,
        max_subtasks: int = 15
    ) -> DecompositionResult:
        """
        Decompose a command into subtasks.
        
        Args:
            command: The user's command
            context: Optional context from memory graph
            max_subtasks: Maximum number of subtasks
            
        Returns:
            DecompositionResult with subtasks
        """
        # Check if this is a simple command
        if self._is_simple_command(command):
            return DecompositionResult(
                original_command=command,
                subtasks=[Subtask(
                    id=1,
                    title=command[:100],
                    description=command,
                    priority=TaskPriority.HIGH
                )],
                complexity_score=0.1
            )
        
        # Try template matching first
        task_type = self._detect_task_type(command)
        if task_type and task_type in self.TASK_TEMPLATES:
            subtasks = self._from_template(task_type, command)
            return DecompositionResult(
                original_command=command,
                subtasks=subtasks,
                complexity_score=self._estimate_complexity(command)
            )
        
        # Use Claude for decomposition
        if self.use_claude and self.claude_client:
            return self._decompose_with_claude(command, context, max_subtasks)
        
        # Fallback: simple decomposition based on structure
        return self._simple_decompose(command)
    
    def _is_simple_command(self, command: str) -> bool:
        """Check if command is simple enough to not need decomposition."""
        # Short commands
        if len(command) < 50:
            return True
        
        # Simple question patterns
        simple_patterns = [
            r'^what\s+is',
            r'^how\s+do\s+i',
            r'^explain\s+',
            r'^show\s+me',
            r'^list\s+',
            r'^define\s+',
            r'^describe\s+'
        ]
        
        for pattern in simple_patterns:
            if re.match(pattern, command.lower()):
                return True
        
        return False
    
    def _detect_task_type(self, command: str) -> Optional[str]:
        """Detect the type of task from command."""
        command_lower = command.lower()
        
        for task_type, keywords in self.TASK_KEYWORDS.items():
            for keyword in keywords:
                if keyword in command_lower:
                    return task_type
        
        return None
    
    def _from_template(self, task_type: str, command: str) -> List[Subtask]:
        """Create subtasks from a template."""
        template = self.TASK_TEMPLATES.get(task_type, [])
        subtasks = []
        
        # Map task names to IDs for dependencies
        task_name_to_id = {}
        
        for i, (title, _) in enumerate(template, 1):
            task_name_to_id[title.lower()] = i
        
        for i, (title, dep_names) in enumerate(template, 1):
            # Resolve dependencies
            dependencies = []
            for dep in dep_names:
                # Find a matching task
                for name, tid in task_name_to_id.items():
                    if dep.lower() in name:
                        dependencies.append(tid)
                        break
            
            subtasks.append(Subtask(
                id=i,
                title=title,
                description=f"Part of: {command[:50]}...",
                priority=TaskPriority.MEDIUM,
                dependencies=dependencies
            ))
        
        return subtasks
    
    def _decompose_with_claude(
        self,
        command: str,
        context: Optional[str],
        max_subtasks: int
    ) -> DecompositionResult:
        """Use Claude to decompose the command."""
        prompt = f"""Break down this command into {max_subtasks} or fewer clear, actionable subtasks.
Each subtask should be specific and independently completable.

Command: {command}

Output as a JSON array of objects with format:
[
    {{"title": "Task title", "description": "Brief description", "complexity": "low|medium|high", "dependencies": []}},
    ...
]

For dependencies, reference the index (0-based) of tasks that must complete first."""
        
        result = self.claude_client.call_for_json(
            prompt,
            context=context,
            task_type="decompose",
            default=[]
        )
        
        if not result:
            return self._simple_decompose(command)
        
        subtasks = []
        for i, item in enumerate(result, 1):
            if isinstance(item, str):
                # Handle simple string format
                subtasks.append(Subtask(
                    id=i,
                    title=item[:100],
                    description=item
                ))
            elif isinstance(item, dict):
                # Handle object format
                deps = item.get("dependencies", [])
                # Convert 0-based to 1-based indices
                deps = [d + 1 for d in deps if isinstance(d, int)]
                
                subtasks.append(Subtask(
                    id=i,
                    title=item.get("title", f"Task {i}")[:100],
                    description=item.get("description", ""),
                    estimated_complexity=item.get("complexity", "medium"),
                    dependencies=deps
                ))
        
        return DecompositionResult(
            original_command=command,
            subtasks=subtasks,
            complexity_score=self._estimate_complexity(command)
        )
    
    def _simple_decompose(self, command: str) -> DecompositionResult:
        """Simple fallback decomposition."""
        subtasks = []
        
        # Check for numbered list in command
        numbered = re.findall(r'(\d+[.)]\s*[^\d]+)', command)
        if numbered:
            for i, item in enumerate(numbered, 1):
                title = re.sub(r'^\d+[.)]\s*', '', item).strip()
                subtasks.append(Subtask(
                    id=i,
                    title=title[:100],
                    description=title
                ))
            return DecompositionResult(
                original_command=command,
                subtasks=subtasks,
                complexity_score=0.3
            )
        
        # Check for comma/semicolon separated items
        for sep in [';', ', and ', ', ']:
            if sep in command:
                parts = command.split(sep)
                if 2 <= len(parts) <= 10:
                    for i, part in enumerate(parts, 1):
                        part = part.strip()
                        if part:
                            subtasks.append(Subtask(
                                id=i,
                                title=part[:100],
                                description=part
                            ))
                    return DecompositionResult(
                        original_command=command,
                        subtasks=subtasks,
                        complexity_score=0.3
                    )
        
        # Default: treat as single task
        return DecompositionResult(
            original_command=command,
            subtasks=[Subtask(
                id=1,
                title=command[:100],
                description=command,
                estimated_complexity="high"
            )],
            complexity_score=self._estimate_complexity(command)
        )
    
    def _estimate_complexity(self, command: str) -> float:
        """Estimate task complexity (0-1)."""
        score = 0.0
        command_lower = command.lower()
        
        # Length factor
        score += min(len(command) / 500, 0.3)
        
        # Complexity keywords
        complex_words = [
            "system", "architecture", "design", "implement", "build",
            "create", "develop", "integrate", "optimize", "scale"
        ]
        score += sum(0.05 for w in complex_words if w in command_lower)
        
        # Technical terms
        tech_words = [
            "api", "database", "server", "client", "kernel", "driver",
            "network", "security", "authentication", "encryption"
        ]
        score += sum(0.03 for w in tech_words if w in command_lower)
        
        return min(score, 1.0)
    
    def update_task_status(
        self,
        result: DecompositionResult,
        task_id: int,
        status: TaskStatus,
        output: Optional[str] = None,
        error: Optional[str] = None
    ):
        """Update a subtask's status."""
        for task in result.subtasks:
            if task.id == task_id:
                task.status = status
                if output:
                    task.output = output
                if error:
                    task.error = error
                break
    
    def get_summary(self, result: DecompositionResult) -> str:
        """Get a human-readable summary of task decomposition."""
        lines = [f"Task Decomposition for: {result.original_command[:50]}..."]
        lines.append(f"Complexity Score: {result.complexity_score:.2f}")
        lines.append(f"Subtasks: {len(result.subtasks)}")
        lines.append("")
        
        completed, total = result.get_progress()
        lines.append(f"Progress: {completed}/{total}")
        lines.append("")
        
        for task in result.subtasks:
            status_emoji = {
                TaskStatus.PENDING: "⏳",
                TaskStatus.IN_PROGRESS: "🔄",
                TaskStatus.COMPLETED: "✅",
                TaskStatus.FAILED: "❌",
                TaskStatus.SKIPPED: "⏭️"
            }.get(task.status, "?")
            
            deps_str = f" (deps: {task.dependencies})" if task.dependencies else ""
            lines.append(f"  {status_emoji} {task.id}. {task.title}{deps_str}")
        
        return "\n".join(lines)
