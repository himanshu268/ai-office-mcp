"""Replay Engine — seek, range queries, state reconstruction, export/import."""

from __future__ import annotations

import json
import logging
from typing import Any

from office_mcp.persistence.postgres import PostgresStore

logger = logging.getLogger(__name__)


class ReplayEngine:
    """Engine for replaying recorded sessions.

    Provides O(log n) seek via PostgreSQL indexes, range queries,
    failure extraction, and session export/import.
    """

    def __init__(self, postgres: PostgresStore) -> None:
        self._pg = postgres

    async def seek(self, session_id: str, timestamp: str) -> list[dict[str, Any]]:
        """Seek to a specific timestamp. Returns events around that time.

        Uses idx_events_session_time index for O(log n) lookup.
        Returns the 10 events before and 10 events after the timestamp.
        """
        # Get events just before the timestamp
        before = await self._pg.pool.fetch(
            """SELECT * FROM events
               WHERE session_id = $1 AND timestamp <= $2
               ORDER BY timestamp DESC, sequence_number DESC
               LIMIT 10""",
            session_id, timestamp,
        )

        # Get events just after the timestamp
        after = await self._pg.pool.fetch(
            """SELECT * FROM events
               WHERE session_id = $1 AND timestamp > $2
               ORDER BY timestamp ASC, sequence_number ASC
               LIMIT 10""",
            session_id, timestamp,
        )

        # Combine and sort chronologically
        all_events = [dict(r) for r in reversed(list(before))] + [dict(r) for r in after]
        return all_events

    async def get_range(
        self, session_id: str, start_seq: int, end_seq: int
    ) -> list[dict[str, Any]]:
        """Get events within a sequence number range."""
        rows = await self._pg.pool.fetch(
            """SELECT * FROM events
               WHERE session_id = $1
                 AND sequence_number >= $2
                 AND sequence_number <= $3
               ORDER BY timestamp, sequence_number""",
            session_id, start_seq, end_seq,
        )
        return [dict(r) for r in rows]

    async def get_failures(self, session_id: str) -> list[dict[str, Any]]:
        """Get all failure events for debugging.

        Uses idx_events_failures partial index for fast lookups.
        """
        return await self._pg.get_failures(session_id)

    async def get_failure_context(
        self, session_id: str, failure_event_id: int, context_count: int = 10
    ) -> dict[str, Any]:
        """Get a failure event with surrounding context events."""
        # Get the failure event
        failure = await self._pg.pool.fetchrow(
            "SELECT * FROM events WHERE id = $1 AND session_id = $2",
            failure_event_id, session_id,
        )
        if not failure:
            return {"error": "Failure event not found"}

        failure_dict = dict(failure)
        timestamp = failure_dict["timestamp"]

        # Get events before the failure
        before = await self._pg.pool.fetch(
            """SELECT * FROM events
               WHERE session_id = $1 AND timestamp < $2
               ORDER BY timestamp DESC, sequence_number DESC
               LIMIT $3""",
            session_id, timestamp, context_count,
        )

        # Get events after the failure
        after = await self._pg.pool.fetch(
            """SELECT * FROM events
               WHERE session_id = $1 AND timestamp > $2
               ORDER BY timestamp ASC, sequence_number ASC
               LIMIT $3""",
            session_id, timestamp, context_count,
        )

        return {
            "failure": failure_dict,
            "before": [dict(r) for r in reversed(list(before))],
            "after": [dict(r) for r in after],
        }

    async def get_agent_timeline(
        self, session_id: str, agent_id: str
    ) -> list[dict[str, Any]]:
        """Get all events for a specific agent (for focus mode)."""
        return await self._pg.query_events(
            session_id=session_id,
            agent_id=agent_id,
            limit=100_000,
        )

    async def reconstruct_state_at(
        self, session_id: str, timestamp: str
    ) -> dict[str, dict[str, Any]]:
        """Reconstruct agent states at a given timestamp.

        Replays events up to the timestamp to build state.
        """
        events = await self._pg.query_events(
            session_id=session_id,
            end_time=timestamp,
            limit=100_000,
        )

        agent_states: dict[str, dict[str, Any]] = {}

        for event in events:
            agent_id = event.get("agent_id")
            if not agent_id:
                continue

            if agent_id not in agent_states:
                agent_states[agent_id] = {
                    "agent_id": agent_id,
                    "status": "unknown",
                    "current_task": None,
                    "last_event": None,
                }

            event_type = event["event_type"]
            state = agent_states[agent_id]

            if event_type == "agent_online":
                state["status"] = "online"
            elif event_type == "agent_offline":
                state["status"] = "offline"
            elif event_type == "agent_busy":
                state["status"] = "busy"
                payload = event.get("payload", {})
                if isinstance(payload, dict):
                    state["current_task"] = payload.get("task_id")
            elif event_type == "agent_idle":
                state["status"] = "idle"
                state["current_task"] = None
            elif event_type in ("task_failed",):
                state["status"] = "error"

            state["last_event"] = event_type

        return agent_states

    async def export_session(self, session_id: str) -> dict[str, Any]:
        """Export a complete session as self-contained JSON."""
        session = await self._pg.get_session(session_id)
        agents = await self._pg.list_agents(session_id)
        events = await self._pg.query_events(session_id, limit=100_000)

        return {
            "version": "1.0",
            "session": session,
            "agents": agents,
            "events": events,
            "metadata": {
                "event_count": len(events),
            },
        }

    async def import_session(self, data: dict[str, Any]) -> str:
        """Import a session from exported JSON. Returns new session_id."""
        import uuid

        session_data = data.get("session", {})
        new_session_id = str(uuid.uuid4())

        # Create session
        await self._pg.insert_session(
            session_id=new_session_id,
            name=session_data.get("name", "Imported Session"),
            framework=session_data.get("framework", "custom"),
            metadata={"imported_from": session_data.get("id", "unknown")},
        )

        # Import agents
        for agent in data.get("agents", []):
            await self._pg.insert_agent(
                session_id=new_session_id,
                agent_id=agent.get("agent_id", "unknown"),
                name=agent.get("name", "Unknown"),
                role=agent.get("role"),
                department=agent.get("department"),
            )

        # Import events with updated session_id
        for event in data.get("events", []):
            event_copy = dict(event)
            event_copy["session_id"] = new_session_id
            await self._pg.insert_event(event_copy)

        logger.info("Imported session %s (%d events)", new_session_id, len(data.get("events", [])))
        return new_session_id
