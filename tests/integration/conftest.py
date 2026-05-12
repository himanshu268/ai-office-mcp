"""Shared fixtures for E2E integration tests.

These tests exercise the full HTTP surface via FastAPI's TestClient,
backed by an in-memory FakePostgres so they run without Docker.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

# Add office-mcp-py package to import path
_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT / "packages" / "office-mcp-py"))


class FakePostgres:
    """In-memory stand-in for PostgresStore — covers all helpers used
    by recorder, ReplayEngine, and HTTP routes."""

    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}
        self.agents: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self._next_id = 1

    async def connect(self) -> None: ...
    async def close(self) -> None: ...
    async def init_db(self) -> None: ...

    @property
    def pool(self) -> Any:
        raise RuntimeError("FakePostgres has no asyncpg pool — use helper methods only")

    async def insert_session(
        self, session_id: str, name: str, framework: str,
        metadata: dict | None = None,
    ) -> None:
        self.sessions[session_id] = {
            "id": session_id, "name": name, "framework": framework,
            "metadata": metadata or {}, "status": "running",
        }

    async def get_session(self, session_id: str) -> dict | None:
        return self.sessions.get(session_id)

    async def list_sessions(self) -> list[dict]:
        return list(self.sessions.values())

    async def update_session_status(self, session_id: str, status: str) -> None:
        if session_id in self.sessions:
            self.sessions[session_id]["status"] = status

    async def insert_agent(
        self, session_id: str, agent_id: str, name: str,
        role: str | None = None, department: str | None = None,
        avatar: str | None = None, metadata: dict | None = None,
    ) -> None:
        self.agents.append({
            "session_id": session_id, "agent_id": agent_id, "name": name,
            "role": role, "department": department, "avatar": avatar,
            "metadata": metadata or {},
        })

    async def list_agents(self, session_id: str) -> list[dict]:
        return [a for a in self.agents if a["session_id"] == session_id]

    async def insert_event(self, event: dict[str, Any]) -> None:
        ev = dict(event)
        ev["id"] = self._next_id
        self._next_id += 1
        self.events.append(ev)

    async def query_events(
        self, session_id: str, agent_id: str | None = None,
        event_types: list[str] | None = None,
        start_time: str | None = None, end_time: str | None = None,
        limit: int = 100, offset: int = 0,
    ) -> list[dict]:
        rows = [e for e in self.events if e["session_id"] == session_id]
        if agent_id:
            rows = [e for e in rows if e.get("agent_id") == agent_id]
        if event_types:
            rows = [e for e in rows if e["event_type"] in event_types]
        if start_time:
            rows = [e for e in rows if e["timestamp"] >= start_time]
        if end_time:
            rows = [e for e in rows if e["timestamp"] <= end_time]
        rows.sort(key=lambda e: (e["timestamp"], e.get("sequence_number", 0)))
        return rows[offset : offset + limit]

    async def count_events(self, session_id: str) -> int:
        return sum(1 for e in self.events if e["session_id"] == session_id)

    async def get_failures(self, session_id: str) -> list[dict]:
        return [
            e for e in self.events
            if e["session_id"] == session_id
            and e["event_type"] in ("task_failed", "tool_failed", "approval_requested")
        ]


@pytest_asyncio.fixture
async def app_client() -> Any:
    """FastAPI app + httpx AsyncClient backed by in-memory persistence.

    Bypasses lifespan and seeds deps directly — httpx's ASGITransport does
    not trigger Starlette lifespan events, so we wire deps manually.
    """
    from contextlib import asynccontextmanager

    from office_mcp.api.app import create_app
    from office_mcp.api.deps import AppDeps
    from office_mcp.replay.engine import ReplayEngine
    from office_mcp.replay.recorder import TimelineRecorder

    @asynccontextmanager
    async def _noop_lifespan(_app: Any):  # noqa: ANN401
        yield

    # Disable real lifespan (which would try to connect to Postgres/Redis).
    app = create_app()
    app.router.lifespan_context = _noop_lifespan  # type: ignore[assignment]

    deps = AppDeps()
    fake = FakePostgres()
    deps.postgres = fake  # type: ignore[assignment]
    deps.recorder = TimelineRecorder(fake)  # type: ignore[arg-type]
    deps.replay = ReplayEngine(fake)  # type: ignore[arg-type]
    deps.event_bus.set_persist_callback(deps.recorder.record)
    await deps.event_bus.start()
    app.state.deps = deps

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, app
    finally:
        await deps.event_bus.stop()
