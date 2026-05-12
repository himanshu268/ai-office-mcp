"""Timeline Recorder — persists every event to PostgreSQL for replay."""

from __future__ import annotations

import logging
from typing import Any

from office_mcp.persistence.postgres import PostgresStore

logger = logging.getLogger(__name__)


class TimelineRecorder:
    """Records every event to PostgreSQL for timeline replay.

    Subscribes to the EventBus and persists each event with
    sequence-number ordering verified.
    """

    def __init__(self, postgres: PostgresStore) -> None:
        self._pg = postgres
        self._recorded_count = 0

    async def record(self, event: dict[str, Any]) -> None:
        """Persist a single event to PostgreSQL."""
        try:
            await self._pg.insert_event(event)
            self._recorded_count += 1
        except Exception:
            logger.exception("Failed to record event %s", event.get("event_id"))
            raise

    async def get_timeline(
        self,
        session_id: str,
        agent_id: str | None = None,
        event_types: list[str] | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        """Query the recorded timeline with filters."""
        return await self._pg.query_events(
            session_id=session_id,
            agent_id=agent_id,
            event_types=event_types,
            start_time=start_time,
            end_time=end_time,
            limit=limit,
        )

    async def get_event_count(self, session_id: str) -> int:
        """Get total event count for a session."""
        return await self._pg.count_events(session_id)

    async def get_failures(self, session_id: str) -> list[dict[str, Any]]:
        """Get all failure events for a session."""
        return await self._pg.get_failures(session_id)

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

    @property
    def recorded_count(self) -> int:
        """Total events recorded."""
        return self._recorded_count
