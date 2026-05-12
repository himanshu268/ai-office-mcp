"""Session & Agent state management."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class Session:
    """Represents a monitoring session."""

    id: str
    name: str
    framework: str  # "crewai" | "langgraph" | "autogen" | "custom"
    status: str = "running"  # "running" | "paused" | "completed" | "failed"
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    ended_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentState:
    """Live state of an agent within a session."""

    agent_id: str
    status: str = "idle"  # "online" | "busy" | "idle" | "offline"
    current_task_id: str | None = None
    last_event_type: str | None = None
    last_event_time: datetime | None = None


class StateManager:
    """Tracks live state of sessions and agents.

    In-memory state with optional persistence callbacks.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._agent_states: dict[str, dict[str, AgentState]] = {}  # session_id → agent_id → state

    def create_session(
        self,
        name: str,
        framework: str,
        session_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Session:
        """Create a new monitoring session."""
        sid = session_id or str(uuid.uuid4())
        session = Session(
            id=sid,
            name=name,
            framework=framework,
            metadata=metadata or {},
        )
        self._sessions[sid] = session
        self._agent_states[sid] = {}
        return session

    def get_session(self, session_id: str) -> Session | None:
        """Get session by ID."""
        return self._sessions.get(session_id)

    def list_sessions(self) -> list[Session]:
        """List all sessions."""
        return list(self._sessions.values())

    def update_session_status(self, session_id: str, status: str) -> Session | None:
        """Update session status."""
        session = self._sessions.get(session_id)
        if session:
            session.status = status
            if status in ("completed", "failed"):
                session.ended_at = datetime.now(timezone.utc)
        return session

    def update_agent_state(
        self,
        session_id: str,
        agent_id: str,
        status: str | None = None,
        current_task_id: str | None = None,
        last_event_type: str | None = None,
    ) -> AgentState:
        """Update or create agent state."""
        if session_id not in self._agent_states:
            self._agent_states[session_id] = {}

        if agent_id not in self._agent_states[session_id]:
            self._agent_states[session_id][agent_id] = AgentState(agent_id=agent_id)

        state = self._agent_states[session_id][agent_id]
        if status is not None:
            state.status = status
        if current_task_id is not None:
            state.current_task_id = current_task_id
        if last_event_type is not None:
            state.last_event_type = last_event_type
        state.last_event_time = datetime.now(timezone.utc)
        return state

    def get_agent_state(self, session_id: str, agent_id: str) -> AgentState | None:
        """Get agent state."""
        return self._agent_states.get(session_id, {}).get(agent_id)

    def list_agent_states(self, session_id: str) -> list[AgentState]:
        """List all agent states in a session."""
        return list(self._agent_states.get(session_id, {}).values())

    def delete_session(self, session_id: str) -> bool:
        """Remove session and its agent states."""
        if session_id in self._sessions:
            del self._sessions[session_id]
            self._agent_states.pop(session_id, None)
            return True
        return False
