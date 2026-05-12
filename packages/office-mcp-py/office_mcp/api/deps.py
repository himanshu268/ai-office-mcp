"""Dependency injection for FastAPI routes."""

from __future__ import annotations

from typing import Any

from office_mcp.engine.event_bus import EventBus
from office_mcp.engine.hitl import HITLEngine
from office_mcp.engine.pause import PauseChecker, set_pause_checker
from office_mcp.engine.registry import AgentRegistry
from office_mcp.engine.state_manager import StateManager
from office_mcp.persistence.postgres import PostgresStore
from office_mcp.persistence.redis_store import RedisStore
from office_mcp.replay.engine import ReplayEngine
from office_mcp.replay.recorder import TimelineRecorder


class AppDeps:
    """Application dependencies container.

    Created once at startup, injected into routes via FastAPI's
    app.state mechanism.
    """

    def __init__(self) -> None:
        self.event_bus = EventBus()
        self.registry = AgentRegistry()
        self.state_manager = StateManager()
        self.hitl = HITLEngine()
        self.pause = PauseChecker()
        set_pause_checker(self.pause)
        self.postgres: PostgresStore | None = None
        self.redis: RedisStore | None = None
        self.recorder: TimelineRecorder | None = None
        self.replay: ReplayEngine | None = None

    async def init(
        self,
        database_url: str | None = None,
        redis_url: str | None = None,
    ) -> None:
        """Initialize all services."""
        # PostgreSQL
        if database_url:
            self.postgres = PostgresStore(database_url)
            await self.postgres.connect()
            await self.postgres.init_db()
            self.recorder = TimelineRecorder(self.postgres)
            self.replay = ReplayEngine(self.postgres)
            # Wire up persistence callback
            self.event_bus.set_persist_callback(self.recorder.record)

        # Redis
        if redis_url:
            self.redis = RedisStore(redis_url)
            await self.redis.connect()
            # Wire up Redis publishing callback
            async def _publish_to_redis(event: dict[str, Any]) -> None:
                assert self.redis is not None
                await self.redis.publish_event(event["session_id"], event)
            self.event_bus.set_redis_callback(_publish_to_redis)

            # Wire pause checker to Redis-backed flag
            async def _pause_flag(session_id: str) -> bool:
                assert self.redis is not None
                return await self.redis.get_pause_flag(session_id)
            self.pause.set_flag_getter(_pause_flag)

        # Start event bus processor
        await self.event_bus.start()

    async def shutdown(self) -> None:
        """Graceful shutdown of all services."""
        await self.event_bus.stop()
        if self.redis:
            await self.redis.close()
        if self.postgres:
            await self.postgres.close()
