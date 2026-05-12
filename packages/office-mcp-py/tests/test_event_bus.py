"""Tests for the Event Bus."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest

from office_mcp.engine.event_bus import EventBus


def _make_event(
    event_type: str = "agent_online",
    session_id: str | None = None,
    agent_id: str = "agent-1",
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a valid test event."""
    return {
        "session_id": session_id or str(uuid.uuid4()),
        "agent_id": agent_id,
        "event_type": event_type,
        "payload": payload or {"agent_id": agent_id, "name": "Test Agent"},
    }


@pytest.fixture
async def bus() -> EventBus:
    """Create and start an EventBus for testing."""
    b = EventBus()
    await b.start()
    yield b  # type: ignore[misc]
    await b.stop()


class TestEventBusEmit:
    """Tests for emit functionality."""

    async def test_emit_assigns_event_id(self, bus: EventBus) -> None:
        event = _make_event()
        result = await bus.emit(event)
        assert "event_id" in result
        assert result["event_id"]  # not empty

    async def test_emit_assigns_sequence_number(self, bus: EventBus) -> None:
        event = _make_event()
        result = await bus.emit(event)
        assert result["sequence_number"] == 0

    async def test_emit_increments_sequence_per_agent(self, bus: EventBus) -> None:
        sid = str(uuid.uuid4())
        e1 = await bus.emit(_make_event(session_id=sid, agent_id="a1"))
        e2 = await bus.emit(_make_event(session_id=sid, agent_id="a1"))
        assert e1["sequence_number"] == 0
        assert e2["sequence_number"] == 1

    async def test_emit_separate_sequences_per_agent(self, bus: EventBus) -> None:
        sid = str(uuid.uuid4())
        e1 = await bus.emit(_make_event(session_id=sid, agent_id="a1"))
        e2 = await bus.emit(_make_event(session_id=sid, agent_id="a2"))
        assert e1["sequence_number"] == 0
        assert e2["sequence_number"] == 0

    async def test_emit_assigns_timestamp(self, bus: EventBus) -> None:
        event = _make_event()
        result = await bus.emit(event)
        assert "timestamp" in result

    async def test_emit_rejects_invalid_event(self, bus: EventBus) -> None:
        with pytest.raises(ValueError, match="Invalid event"):
            await bus.emit({"bad": "event"})


class TestEventBusSubscribe:
    """Tests for subscribe/unsubscribe."""

    async def test_subscribe_receives_events(self, bus: EventBus) -> None:
        received: list[dict[str, Any]] = []

        async def handler(event: dict[str, Any]) -> None:
            received.append(event)

        bus.subscribe(handler, event_type="agent_online")
        await bus.emit(_make_event(event_type="agent_online"))
        await asyncio.sleep(0.2)  # Let queue process
        assert len(received) == 1

    async def test_subscribe_filters_by_type(self, bus: EventBus) -> None:
        received: list[dict[str, Any]] = []

        async def handler(event: dict[str, Any]) -> None:
            received.append(event)

        bus.subscribe(handler, event_type="task_started")
        await bus.emit(_make_event(event_type="agent_online"))
        await asyncio.sleep(0.2)
        assert len(received) == 0

    async def test_global_subscriber_receives_all(self, bus: EventBus) -> None:
        received: list[dict[str, Any]] = []

        async def handler(event: dict[str, Any]) -> None:
            received.append(event)

        bus.subscribe(handler)  # No event_type filter
        await bus.emit(_make_event(event_type="agent_online"))
        await bus.emit(_make_event(event_type="task_started", payload={"task_id": "t1", "agent_id": "a1"}))
        await asyncio.sleep(0.2)
        assert len(received) == 2

    async def test_unsubscribe(self, bus: EventBus) -> None:
        received: list[dict[str, Any]] = []

        async def handler(event: dict[str, Any]) -> None:
            received.append(event)

        sub_id = bus.subscribe(handler)
        bus.unsubscribe(sub_id)
        await bus.emit(_make_event())
        await asyncio.sleep(0.2)
        assert len(received) == 0
