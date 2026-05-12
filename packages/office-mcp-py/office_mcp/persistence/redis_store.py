"""Redis persistence — streams, state cache, pub/sub."""

from __future__ import annotations

import json
import logging
from typing import Any

import redis.asyncio as redis

logger = logging.getLogger(__name__)


class RedisStore:
    """Redis storage for live event streams and agent state cache."""

    def __init__(self, url: str = "redis://localhost:6379") -> None:
        self._url = url
        self._client: redis.Redis | None = None

    async def connect(self) -> None:
        """Create Redis connection."""
        self._client = redis.from_url(self._url, decode_responses=True)
        await self._client.ping()
        logger.info("Redis connected")

    async def close(self) -> None:
        """Close Redis connection."""
        if self._client:
            await self._client.aclose()
            logger.info("Redis disconnected")

    @property
    def client(self) -> redis.Redis:
        """Get the Redis client."""
        assert self._client is not None, "Not connected. Call connect() first."
        return self._client

    # ── Event Stream ──────────────────────────────────────────

    async def publish_event(self, session_id: str, event: dict[str, Any]) -> str:
        """Add event to session stream. Returns stream entry ID."""
        stream_key = f"session:{session_id}:events"
        entry_id = await self.client.xadd(
            stream_key,
            {"data": json.dumps(event)},
            maxlen=100_000,
            approximate=True,
        )
        # Also publish for instant notification
        await self.client.publish(
            f"session:{session_id}:live",
            json.dumps({"event_id": event.get("event_id"), "type": event.get("event_type")}),
        )
        return str(entry_id)

    async def read_events(
        self,
        session_id: str,
        last_id: str = "0-0",
        count: int = 100,
        block_ms: int = 0,
    ) -> list[dict[str, Any]]:
        """Read events from session stream."""
        stream_key = f"session:{session_id}:events"
        entries = await self.client.xread(
            {stream_key: last_id}, count=count, block=block_ms
        )
        events = []
        for _stream, messages in entries:
            for msg_id, data in messages:
                event = json.loads(data["data"])
                event["_stream_id"] = msg_id
                events.append(event)
        return events

    # ── Agent State Cache ─────────────────────────────────────

    async def set_agent_state(
        self, session_id: str, agent_id: str, state: dict[str, Any]
    ) -> None:
        """Cache agent state in Redis hash."""
        key = f"session:{session_id}:agent:{agent_id}"
        await self.client.hset(key, mapping={k: json.dumps(v) for k, v in state.items()})
        await self.client.expire(key, 86400)  # 24h TTL

    async def get_agent_state(self, session_id: str, agent_id: str) -> dict[str, Any]:
        """Get cached agent state."""
        key = f"session:{session_id}:agent:{agent_id}"
        data = await self.client.hgetall(key)
        return {k: json.loads(v) for k, v in data.items()} if data else {}

    # ── Pause Flag ────────────────────────────────────────────

    async def set_pause_flag(self, session_id: str, paused: bool) -> None:
        """Set the pause flag for a session."""
        key = f"session:{session_id}:paused"
        await self.client.set(key, "1" if paused else "0")

    async def get_pause_flag(self, session_id: str) -> bool:
        """Check if session is paused."""
        key = f"session:{session_id}:paused"
        value = await self.client.get(key)
        return value == "1"

    # ── Task State ────────────────────────────────────────────

    async def set_task_state(
        self, session_id: str, task_id: str, state: dict[str, Any]
    ) -> None:
        """Cache task state."""
        key = f"session:{session_id}:tasks"
        await self.client.hset(key, task_id, json.dumps(state))
        await self.client.expire(key, 86400)

    async def get_task_state(self, session_id: str, task_id: str) -> dict[str, Any] | None:
        """Get cached task state."""
        key = f"session:{session_id}:tasks"
        data = await self.client.hget(key, task_id)
        return json.loads(data) if data else None

    # ── Cleanup ───────────────────────────────────────────────

    async def cleanup_session(self, session_id: str) -> None:
        """Remove all Redis keys for a session."""
        pattern = f"session:{session_id}:*"
        async for key in self.client.scan_iter(match=pattern):
            await self.client.delete(key)
