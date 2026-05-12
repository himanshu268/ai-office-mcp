"""Tests for ReplayEngine — export/import roundtrip, failure context, focus."""

from __future__ import annotations

from typing import Any

import pytest

from office_mcp.replay.engine import ReplayEngine


class FakePostgres:
    """In-memory stand-in for PostgresStore used in ReplayEngine tests."""

    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}
        self.agents: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self._next_id = 1

    # ── Sessions ─────────────────────────────────────────────
    async def insert_session(
        self, session_id: str, name: str, framework: str, metadata: dict | None = None,
    ) -> None:
        self.sessions[session_id] = {
            "id": session_id, "name": name, "framework": framework,
            "metadata": metadata or {},
        }

    async def get_session(self, session_id: str) -> dict | None:
        return self.sessions.get(session_id)

    # ── Agents ───────────────────────────────────────────────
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

    # ── Events ───────────────────────────────────────────────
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

    async def get_failures(self, session_id: str) -> list[dict]:
        return [
            e for e in self.events
            if e["session_id"] == session_id
            and e["event_type"] in ("task_failed", "tool_failed")
        ]

    async def count_events(self, session_id: str) -> int:
        return sum(1 for e in self.events if e["session_id"] == session_id)


def _ev(
    sid: str, agent_id: str | None, etype: str, ts: str,
    seq: int, payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "session_id": sid, "agent_id": agent_id, "event_type": etype,
        "timestamp": ts, "sequence_number": seq, "payload": payload or {},
        "metadata": {},
    }


@pytest.fixture
async def populated() -> tuple[FakePostgres, ReplayEngine]:
    pg = FakePostgres()
    await pg.insert_session("s1", "Test Run", "custom")
    await pg.insert_agent("s1", "a1", "Alice", role="Researcher")
    await pg.insert_agent("s1", "a2", "Bob", role="Engineer")

    await pg.insert_event(_ev("s1", "a1", "agent_online", "2026-05-09T10:00:00Z", 0, {"agent_id": "a1", "name": "Alice"}))
    await pg.insert_event(_ev("s1", "a1", "agent_busy", "2026-05-09T10:00:01Z", 1, {"agent_id": "a1", "task_id": "t1"}))
    await pg.insert_event(_ev("s1", "a2", "agent_online", "2026-05-09T10:00:02Z", 2, {"agent_id": "a2", "name": "Bob"}))
    await pg.insert_event(_ev("s1", "a1", "task_failed", "2026-05-09T10:00:03Z", 3, {"task_id": "t1", "agent_id": "a1", "error": "boom"}))
    await pg.insert_event(_ev("s1", "a1", "agent_idle", "2026-05-09T10:00:04Z", 4, {"agent_id": "a1"}))

    return pg, ReplayEngine(pg)  # type: ignore[arg-type]


async def test_get_failures_returns_failure_events(populated: Any) -> None:
    _, engine = populated
    rows = await engine.get_failures("s1")
    assert len(rows) == 1
    assert rows[0]["event_type"] == "task_failed"
    assert rows[0]["payload"]["error"] == "boom"


async def test_get_agent_timeline_filters_by_agent(populated: Any) -> None:
    _, engine = populated
    a1 = await engine.get_agent_timeline("s1", "a1")
    a2 = await engine.get_agent_timeline("s1", "a2")
    assert all(e["agent_id"] == "a1" for e in a1)
    assert all(e["agent_id"] == "a2" for e in a2)
    assert len(a1) == 4
    assert len(a2) == 1


async def test_reconstruct_state_at(populated: Any) -> None:
    _, engine = populated
    # After all events, a1 should be idle, a2 online
    states = await engine.reconstruct_state_at("s1", "2026-05-09T10:00:10Z")
    assert states["a1"]["status"] == "idle"
    assert states["a2"]["status"] == "online"


async def test_export_import_roundtrip(populated: Any) -> None:
    pg, engine = populated
    exported = await engine.export_session("s1")

    assert exported["version"] == "1.0"
    assert exported["metadata"]["event_count"] == 5
    assert len(exported["agents"]) == 2
    assert len(exported["events"]) == 5

    # Import — should create a new session with all events
    new_id = await engine.import_session(exported)
    assert new_id != "s1"

    new_session = await pg.get_session(new_id)
    assert new_session is not None
    new_agents = await pg.list_agents(new_id)
    assert len(new_agents) == 2

    # Replay must be identical: same event ordering for the new session
    re_exported = await engine.export_session(new_id)
    orig_types = [e["event_type"] for e in exported["events"]]
    new_types = [e["event_type"] for e in re_exported["events"]]
    assert orig_types == new_types
