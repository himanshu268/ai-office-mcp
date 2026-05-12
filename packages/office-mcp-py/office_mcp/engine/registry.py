"""Agent Registry — central directory of registered agents."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class AgentRecord:
    """Agent metadata record."""

    session_id: str
    agent_id: str
    name: str
    role: str | None = None
    department: str | None = None
    avatar: str | None = None
    status: str = "online"  # "online" | "busy" | "idle" | "offline"
    current_task_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    registered_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dictionary."""
        return {
            "session_id": self.session_id,
            "agent_id": self.agent_id,
            "name": self.name,
            "role": self.role,
            "department": self.department,
            "avatar": self.avatar,
            "status": self.status,
            "current_task_id": self.current_task_id,
            "metadata": self.metadata,
            "registered_at": self.registered_at.isoformat(),
        }


class AgentRegistry:
    """Central directory of registered agents.

    Provides in-memory storage with methods for CRUD operations.
    Persistence to PostgreSQL and Redis is handled via callbacks.
    """

    def __init__(self) -> None:
        # {session_id: {agent_id: AgentRecord}}
        self._agents: dict[str, dict[str, AgentRecord]] = {}

    async def register_agent(
        self,
        session_id: str,
        agent_id: str,
        name: str,
        role: str | None = None,
        department: str | None = None,
        avatar: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AgentRecord:
        """Register an agent with display metadata for the virtual office."""
        if session_id not in self._agents:
            self._agents[session_id] = {}

        record = AgentRecord(
            session_id=session_id,
            agent_id=agent_id,
            name=name,
            role=role,
            department=department,
            avatar=avatar,
            metadata=metadata or {},
        )
        self._agents[session_id][agent_id] = record
        logger.info("Registered agent %s (%s) in session %s", agent_id, name, session_id)
        return record

    async def get_agent(self, session_id: str, agent_id: str) -> AgentRecord | None:
        """Get agent by session and agent ID."""
        return self._agents.get(session_id, {}).get(agent_id)

    async def list_agents(self, session_id: str) -> list[AgentRecord]:
        """List all agents in a session."""
        return list(self._agents.get(session_id, {}).values())

    async def update_agent(
        self,
        session_id: str,
        agent_id: str,
        **kwargs: Any,
    ) -> AgentRecord | None:
        """Update agent fields. Returns None if not found."""
        record = await self.get_agent(session_id, agent_id)
        if record is None:
            return None

        for key, value in kwargs.items():
            if hasattr(record, key):
                setattr(record, key, value)
            else:
                record.metadata[key] = value
        return record

    async def deregister_agent(self, session_id: str, agent_id: str) -> bool:
        """Remove agent from registry. Returns True if found."""
        agents = self._agents.get(session_id, {})
        if agent_id in agents:
            agents[agent_id].status = "offline"
            del agents[agent_id]
            logger.info("Deregistered agent %s from session %s", agent_id, session_id)
            return True
        return False

    async def clear_session(self, session_id: str) -> None:
        """Remove all agents for a session."""
        self._agents.pop(session_id, None)

    def agent_count(self, session_id: str) -> int:
        """Get number of agents in a session."""
        return len(self._agents.get(session_id, {}))
