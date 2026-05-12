"""PostgreSQL persistence layer."""

from __future__ import annotations

import json
import logging
from typing import Any

import asyncpg

logger = logging.getLogger(__name__)

# SQL for creating tables
INIT_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    id UUID PRIMARY KEY,
    name TEXT NOT NULL,
    framework TEXT NOT NULL CHECK (framework IN ('crewai','langgraph','autogen','custom')),
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running','paused','completed','failed')),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS agents (
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    agent_id TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT,
    department TEXT,
    avatar TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    PRIMARY KEY (session_id, agent_id)
);

CREATE TABLE IF NOT EXISTS events (
    id BIGSERIAL PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    agent_id TEXT,
    event_type TEXT NOT NULL,
    sequence_number BIGINT NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL,
    payload JSONB NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (session_id, agent_id, sequence_number)
);

CREATE INDEX IF NOT EXISTS idx_events_session_time
    ON events (session_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_events_session_agent
    ON events (session_id, agent_id, sequence_number);
CREATE INDEX IF NOT EXISTS idx_events_failures
    ON events (session_id, timestamp)
    WHERE event_type IN ('task_failed','tool_failed','approval_requested');
"""


class PostgresStore:
    """PostgreSQL storage for sessions, agents, and events."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        """Create connection pool."""
        self._pool = await asyncpg.create_pool(self._dsn, min_size=2, max_size=10)
        logger.info("PostgreSQL connected")

    async def close(self) -> None:
        """Close connection pool."""
        if self._pool:
            await self._pool.close()
            logger.info("PostgreSQL disconnected")

    async def init_db(self) -> None:
        """Run table creation SQL."""
        assert self._pool is not None
        async with self._pool.acquire() as conn:
            await conn.execute(INIT_SQL)
        logger.info("Database tables initialized")

    @property
    def pool(self) -> asyncpg.Pool:
        """Get the connection pool."""
        assert self._pool is not None, "Not connected. Call connect() first."
        return self._pool

    # ── Sessions ──────────────────────────────────────────────

    async def insert_session(
        self, session_id: str, name: str, framework: str, metadata: dict[str, Any] | None = None
    ) -> None:
        """Insert a new session."""
        await self.pool.execute(
            """INSERT INTO sessions (id, name, framework, metadata)
               VALUES ($1, $2, $3, $4)
               ON CONFLICT (id) DO NOTHING""",
            session_id, name, framework, json.dumps(metadata or {}),
        )

    async def get_session(self, session_id: str) -> dict[str, Any] | None:
        """Get session by ID."""
        row = await self.pool.fetchrow(
            "SELECT * FROM sessions WHERE id = $1", session_id
        )
        return dict(row) if row else None

    async def list_sessions(self) -> list[dict[str, Any]]:
        """List all sessions."""
        rows = await self.pool.fetch("SELECT * FROM sessions ORDER BY started_at DESC")
        return [dict(r) for r in rows]

    async def update_session_status(self, session_id: str, status: str) -> None:
        """Update session status."""
        if status in ("completed", "failed"):
            await self.pool.execute(
                "UPDATE sessions SET status = $2, ended_at = NOW() WHERE id = $1",
                session_id, status,
            )
        else:
            await self.pool.execute(
                "UPDATE sessions SET status = $2 WHERE id = $1",
                session_id, status,
            )

    # ── Agents ────────────────────────────────────────────────

    async def insert_agent(
        self,
        session_id: str,
        agent_id: str,
        name: str,
        role: str | None = None,
        department: str | None = None,
        avatar: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Insert or update an agent."""
        await self.pool.execute(
            """INSERT INTO agents (session_id, agent_id, name, role, department, avatar, metadata)
               VALUES ($1, $2, $3, $4, $5, $6, $7)
               ON CONFLICT (session_id, agent_id) DO UPDATE
               SET name = $3, role = $4, department = $5, avatar = $6, metadata = $7""",
            session_id, agent_id, name, role, department, avatar, json.dumps(metadata or {}),
        )

    async def list_agents(self, session_id: str) -> list[dict[str, Any]]:
        """List agents in a session."""
        rows = await self.pool.fetch(
            "SELECT * FROM agents WHERE session_id = $1", session_id
        )
        return [dict(r) for r in rows]

    # ── Events ────────────────────────────────────────────────

    async def insert_event(self, event: dict[str, Any]) -> None:
        """Insert an event into the timeline."""
        from datetime import datetime
        ts = event["timestamp"]
        if isinstance(ts, str):
            # Postgres TIMESTAMPTZ accepts datetime, not ISO string
            ts = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        await self.pool.execute(
            """INSERT INTO events (session_id, agent_id, event_type, sequence_number,
                                   timestamp, payload, metadata)
               VALUES ($1, $2, $3, $4, $5, $6, $7)""",
            event["session_id"],
            event.get("agent_id"),
            event["event_type"],
            event["sequence_number"],
            ts,
            json.dumps(event["payload"]),
            json.dumps(event.get("metadata", {})),
        )

    async def query_events(
        self,
        session_id: str,
        agent_id: str | None = None,
        event_types: list[str] | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Query events with filters."""
        conditions = ["session_id = $1"]
        params: list[Any] = [session_id]
        idx = 2

        if agent_id:
            conditions.append(f"agent_id = ${idx}")
            params.append(agent_id)
            idx += 1

        if event_types:
            conditions.append(f"event_type = ANY(${idx})")
            params.append(event_types)
            idx += 1

        if start_time:
            conditions.append(f"timestamp >= ${idx}")
            params.append(start_time)
            idx += 1

        if end_time:
            conditions.append(f"timestamp <= ${idx}")
            params.append(end_time)
            idx += 1

        where = " AND ".join(conditions)
        params.extend([limit, offset])

        rows = await self.pool.fetch(
            f"""SELECT * FROM events WHERE {where}
                ORDER BY timestamp, sequence_number
                LIMIT ${idx} OFFSET ${idx + 1}""",
            *params,
        )
        return [_row_to_event(r) for r in rows]

    async def count_events(self, session_id: str) -> int:
        """Count events in a session."""
        row = await self.pool.fetchrow(
            "SELECT COUNT(*) as cnt FROM events WHERE session_id = $1", session_id
        )
        return int(row["cnt"]) if row else 0

    async def get_failures(self, session_id: str) -> list[dict[str, Any]]:
        """Get failed events using the partial index."""
        rows = await self.pool.fetch(
            """SELECT * FROM events WHERE session_id = $1
               AND event_type IN ('task_failed', 'tool_failed', 'approval_requested')
               ORDER BY timestamp""",
            session_id,
        )
        return [_row_to_event(r) for r in rows]


def _row_to_event(row: Any) -> dict[str, Any]:
    """Convert an asyncpg row into a JSON-friendly event dict.

    JSONB columns come back as strings; decode them so frontend consumers
    can read `payload.name` instead of parsing a JSON string. Timestamps
    convert to ISO-8601 strings.
    """
    d = dict(row)
    payload = d.get("payload")
    if isinstance(payload, str):
        try:
            d["payload"] = json.loads(payload)
        except Exception:
            d["payload"] = {}
    metadata = d.get("metadata")
    if isinstance(metadata, str):
        try:
            d["metadata"] = json.loads(metadata)
        except Exception:
            d["metadata"] = {}
    ts = d.get("timestamp")
    if ts is not None and not isinstance(ts, str):
        # datetime → ISO string with Z suffix
        d["timestamp"] = ts.isoformat().replace("+00:00", "Z")
    # Expose stable string event_id so frontend has a unique React key
    if d.get("id") is not None and "event_id" not in d:
        d["event_id"] = f"db-{d['id']}"
    return d
