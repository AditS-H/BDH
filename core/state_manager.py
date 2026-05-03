"""
State Manager module for BDH-Claude Wrapper.

Handles persistent state storage using SQLite, session management,
and state serialization/deserialization.
"""

import json
import sqlite3
from pathlib import Path
from typing import Optional, List, Dict, Any
from datetime import datetime
from dataclasses import dataclass, field
import threading

from .memory_graph import MemoryGraph


@dataclass
class Session:
    """Represents a conversation session."""
    session_id: str
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    name: str = "default"
    description: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    interaction_count: int = 0
    
    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "name": self.name,
            "description": self.description,
            "metadata": self.metadata,
            "interaction_count": self.interaction_count
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> "Session":
        return cls(**data)


@dataclass
class Interaction:
    """Represents a single user-AI interaction."""
    interaction_id: int
    session_id: str
    timestamp: str
    command: str
    response: str
    subtasks: List[str] = field(default_factory=list)
    concepts_extracted: List[str] = field(default_factory=list)
    verified: bool = False
    execution_time: float = 0.0
    tokens_used: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)


class StateManager:
    """
    State Manager for persistent storage of BDH states.
    
    Uses SQLite for durability and supports:
    - Multiple sessions
    - State versioning and history
    - Automatic backup and recovery
    - Thread-safe operations
    """
    
    def __init__(
        self,
        db_path: str = "bdh_state.db",
        auto_save: bool = True,
        max_history: int = 100
    ):
        """
        Initialize the State Manager.
        
        Args:
            db_path: Path to SQLite database file
            auto_save: Automatically save after each interaction
            max_history: Maximum number of historical states to keep
        """
        self.db_path = Path(db_path)
        self.auto_save = auto_save
        self.max_history = max_history
        self._lock = threading.Lock()
        
        # Current state
        self.current_session: Optional[Session] = None
        self.memory_graph: MemoryGraph = MemoryGraph()
        
        # Initialize database
        self._init_db()
    
    def _init_db(self):
        """Initialize database schema."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            # Sessions table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    name TEXT,
                    description TEXT,
                    metadata TEXT,
                    interaction_count INTEGER DEFAULT 0
                )
            ''')
            
            # States table (graph snapshots)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS states (
                    state_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    graph_data TEXT NOT NULL,
                    version INTEGER DEFAULT 1,
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
                )
            ''')
            
            # Interactions table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS interactions (
                    interaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    command TEXT NOT NULL,
                    response TEXT,
                    subtasks TEXT,
                    concepts_extracted TEXT,
                    verified INTEGER DEFAULT 0,
                    execution_time REAL DEFAULT 0,
                    tokens_used INTEGER DEFAULT 0,
                    metadata TEXT,
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
                )
            ''')
            
            # Create indices
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_states_session ON states(session_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_interactions_session ON interactions(session_id)')
            
            conn.commit()
            conn.close()
    
    def create_session(
        self,
        name: str = "default",
        description: str = "",
        metadata: Optional[Dict[str, Any]] = None
    ) -> Session:
        """
        Create a new session.
        
        Args:
            name: Session name
            description: Session description
            metadata: Additional metadata
            
        Returns:
            Created Session object
        """
        import uuid
        
        session = Session(
            session_id=str(uuid.uuid4()),
            name=name,
            description=description,
            metadata=metadata or {}
        )
        
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT INTO sessions (session_id, created_at, updated_at, name, description, metadata, interaction_count)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                session.session_id,
                session.created_at,
                session.updated_at,
                session.name,
                session.description,
                json.dumps(session.metadata),
                0
            ))
            
            conn.commit()
            conn.close()
        
        self.current_session = session
        self.memory_graph = MemoryGraph()
        
        return session
    
    def load_session(self, session_id: str) -> Optional[Session]:
        """
        Load an existing session.
        
        Args:
            session_id: Session ID to load
            
        Returns:
            Session object if found, None otherwise
        """
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            cursor.execute('SELECT * FROM sessions WHERE session_id = ?', (session_id,))
            row = cursor.fetchone()
            
            if not row:
                conn.close()
                return None
            
            session = Session(
                session_id=row[0],
                created_at=row[1],
                updated_at=row[2],
                name=row[3],
                description=row[4],
                metadata=json.loads(row[5]) if row[5] else {},
                interaction_count=row[6]
            )
            
            # Load latest state
            cursor.execute('''
                SELECT graph_data FROM states 
                WHERE session_id = ? 
                ORDER BY state_id DESC LIMIT 1
            ''', (session_id,))
            
            state_row = cursor.fetchone()
            if state_row:
                self.memory_graph = MemoryGraph.from_json(state_row[0])
            else:
                self.memory_graph = MemoryGraph()
            
            conn.close()
        
        self.current_session = session
        return session
    
    def load_latest_session(self) -> Optional[Session]:
        """Load the most recently updated session."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            cursor.execute('SELECT session_id FROM sessions ORDER BY updated_at DESC LIMIT 1')
            row = cursor.fetchone()
            conn.close()
            
            if row:
                return self.load_session(row[0])
        
        return None
    
    def list_sessions(self) -> List[Session]:
        """List all sessions."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            cursor.execute('SELECT * FROM sessions ORDER BY updated_at DESC')
            rows = cursor.fetchall()
            conn.close()
        
        return [
            Session(
                session_id=row[0],
                created_at=row[1],
                updated_at=row[2],
                name=row[3],
                description=row[4],
                metadata=json.loads(row[5]) if row[5] else {},
                interaction_count=row[6]
            )
            for row in rows
        ]
    
    def save_state(self):
        """Save current state to database."""
        if not self.current_session:
            return
        
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            # Get current version
            cursor.execute('''
                SELECT MAX(version) FROM states WHERE session_id = ?
            ''', (self.current_session.session_id,))
            
            row = cursor.fetchone()
            version = (row[0] or 0) + 1
            
            # Save state
            cursor.execute('''
                INSERT INTO states (session_id, timestamp, graph_data, version)
                VALUES (?, ?, ?, ?)
            ''', (
                self.current_session.session_id,
                datetime.now().isoformat(),
                self.memory_graph.to_json(),
                version
            ))
            
            # Update session timestamp
            cursor.execute('''
                UPDATE sessions SET updated_at = ? WHERE session_id = ?
            ''', (datetime.now().isoformat(), self.current_session.session_id))
            
            # Prune old states if needed
            cursor.execute('''
                SELECT COUNT(*) FROM states WHERE session_id = ?
            ''', (self.current_session.session_id,))
            
            count = cursor.fetchone()[0]
            if count > self.max_history:
                cursor.execute('''
                    DELETE FROM states WHERE session_id = ? AND state_id IN (
                        SELECT state_id FROM states WHERE session_id = ?
                        ORDER BY state_id ASC LIMIT ?
                    )
                ''', (self.current_session.session_id, self.current_session.session_id, count - self.max_history))
            
            conn.commit()
            conn.close()
    
    def record_interaction(
        self,
        command: str,
        response: str,
        subtasks: Optional[List[str]] = None,
        concepts: Optional[List[str]] = None,
        verified: bool = False,
        execution_time: float = 0.0,
        tokens_used: int = 0,
        metadata: Optional[Dict[str, Any]] = None
    ) -> int:
        """
        Record an interaction in the database.
        
        Returns:
            Interaction ID
        """
        if not self.current_session:
            self.create_session()
        
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT INTO interactions (
                    session_id, timestamp, command, response, subtasks,
                    concepts_extracted, verified, execution_time, tokens_used, metadata
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                self.current_session.session_id,
                datetime.now().isoformat(),
                command,
                response,
                json.dumps(subtasks or []),
                json.dumps(concepts or []),
                1 if verified else 0,
                execution_time,
                tokens_used,
                json.dumps(metadata or {})
            ))
            
            interaction_id = cursor.lastrowid
            
            # Update session interaction count
            cursor.execute('''
                UPDATE sessions 
                SET interaction_count = interaction_count + 1, updated_at = ?
                WHERE session_id = ?
            ''', (datetime.now().isoformat(), self.current_session.session_id))
            
            conn.commit()
            conn.close()
        
        self.current_session.interaction_count += 1
        
        if self.auto_save:
            self.save_state()
        
        return interaction_id
    
    def get_interactions(
        self,
        session_id: Optional[str] = None,
        limit: int = 50
    ) -> List[Interaction]:
        """Get interactions for a session."""
        sid = session_id or (self.current_session.session_id if self.current_session else None)
        if not sid:
            return []
        
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT * FROM interactions 
                WHERE session_id = ? 
                ORDER BY timestamp DESC 
                LIMIT ?
            ''', (sid, limit))
            
            rows = cursor.fetchall()
            conn.close()
        
        return [
            Interaction(
                interaction_id=row[0],
                session_id=row[1],
                timestamp=row[2],
                command=row[3],
                response=row[4],
                subtasks=json.loads(row[5]) if row[5] else [],
                concepts_extracted=json.loads(row[6]) if row[6] else [],
                verified=bool(row[7]),
                execution_time=row[8],
                tokens_used=row[9],
                metadata=json.loads(row[10]) if row[10] else {}
            )
            for row in rows
        ]
    
    def _score_interaction_for_query(self, interaction: Interaction, query: str, recency_rank: int) -> float:
        """Score interaction relevance for query-aware retrieval."""
        query_lower = query.lower().strip()
        if not query_lower:
            return 0.0

        text = f"{interaction.command}\n{interaction.response[:1200]}".lower()
        query_words = [w for w in query_lower.replace("-", " ").replace("_", " ").split() if len(w) > 2]
        if not query_words:
            query_words = [query_lower]

        overlap = sum(1 for word in query_words if word in text)
        overlap_score = overlap / max(len(query_words), 1)
        phrase_bonus = 0.25 if query_lower in text else 0.0
        recency_bonus = max(0.0, 0.2 - (recency_rank * 0.01))
        return overlap_score + phrase_bonus + recency_bonus

    def get_context_summary(self, max_interactions: int = 5, query: Optional[str] = None) -> str:
        """
        Get a summary of recent context for prompt injection.
        
        Args:
            max_interactions: Maximum interactions to include
            query: Optional user query for query-aware retrieval
            
        Returns:
            Formatted context string
        """
        parts = []
        
        # Graph summary (query-aware when available)
        if query and query.strip():
            graph_summary = self.memory_graph.get_query_summary(query=query)
        else:
            graph_summary = self.memory_graph.get_summary()
        if graph_summary:
            parts.append(graph_summary)
        
        # Interactions (query-relevant when query provided)
        interactions = self.get_interactions(limit=max(max_interactions * 6, 20))
        if query and query.strip():
            scored = [
                (self._score_interaction_for_query(interaction, query, idx), interaction)
                for idx, interaction in enumerate(interactions)
            ]
            scored = [item for item in scored if item[0] > 0]
            scored.sort(key=lambda x: x[0], reverse=True)
            selected = [interaction for _, interaction in scored[:max_interactions]]
            if not selected:
                selected = interactions[:max_interactions]
            interactions = selected
        else:
            interactions = interactions[:max_interactions]

        if interactions:
            parts.append("\n## Recent Conversation History")
            for interaction in reversed(interactions):
                cmd_preview = interaction.command[:100] + "..." if len(interaction.command) > 100 else interaction.command
                resp_preview = interaction.response[:200] + "..." if len(interaction.response) > 200 else interaction.response
                parts.append(f"\n**User**: {cmd_preview}")
                parts.append(f"**Assistant**: {resp_preview}")
        
        return "\n".join(parts) if parts else "No prior context available."
    
    def rollback_state(self, versions_back: int = 1) -> bool:
        """
        Rollback to a previous state version.
        
        Args:
            versions_back: Number of versions to go back
            
        Returns:
            True if successful
        """
        if not self.current_session:
            return False
        
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT graph_data FROM states 
                WHERE session_id = ? 
                ORDER BY state_id DESC 
                LIMIT 1 OFFSET ?
            ''', (self.current_session.session_id, versions_back))
            
            row = cursor.fetchone()
            conn.close()
            
            if row:
                self.memory_graph = MemoryGraph.from_json(row[0])
                return True
        
        return False
    
    def delete_session(self, session_id: str) -> bool:
        """Delete a session and all its data."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            cursor.execute('DELETE FROM interactions WHERE session_id = ?', (session_id,))
            cursor.execute('DELETE FROM states WHERE session_id = ?', (session_id,))
            cursor.execute('DELETE FROM sessions WHERE session_id = ?', (session_id,))
            
            conn.commit()
            conn.close()
        
        if self.current_session and self.current_session.session_id == session_id:
            self.current_session = None
            self.memory_graph = MemoryGraph()
        
        return True
    
    def export_session(self, session_id: Optional[str] = None) -> dict:
        """Export a session to a dictionary."""
        sid = session_id or (self.current_session.session_id if self.current_session else None)
        if not sid:
            return {}
        
        session = self.load_session(sid) if sid != (self.current_session.session_id if self.current_session else None) else self.current_session
        interactions = self.get_interactions(sid, limit=1000)
        
        return {
            "session": session.to_dict() if session else None,
            "graph": self.memory_graph.to_dict(),
            "interactions": [
                {
                    "command": i.command,
                    "response": i.response,
                    "timestamp": i.timestamp,
                    "subtasks": i.subtasks,
                    "verified": i.verified
                }
                for i in interactions
            ]
        }
    
    def import_session(self, data: dict) -> Session:
        """Import a session from a dictionary."""
        # Create session
        session_data = data.get("session", {})
        session = self.create_session(
            name=session_data.get("name", "imported"),
            description=session_data.get("description", "Imported session"),
            metadata=session_data.get("metadata", {})
        )
        
        # Import graph
        if "graph" in data:
            self.memory_graph = MemoryGraph.from_dict(data["graph"])
            self.save_state()
        
        return session
    
    def close(self):
        """Close the state manager and save any pending state."""
        if self.current_session:
            self.save_state()
