"""Contract tests for all adapters — validates emitted events against schemas."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any
from unittest.mock import MagicMock

import pytest

from office_mcp.adapters.generic import GenericAdapter
from office_mcp.engine.event_bus import EventBus
from office_mcp.engine.validator import validate_event


@pytest.fixture
async def bus() -> EventBus:
    b = EventBus()
    await b.start()
    yield b  # type: ignore[misc]
    await b.stop()


class TestGenericAdapterContract:
    """Contract tests for the Generic adapter."""

    async def test_emit_validates_payload(self, bus: EventBus) -> None:
        adapter = GenericAdapter(bus)
        await adapter.attach()

        # Valid event should succeed
        result = await adapter.emit({
            "event_type": "agent_online",
            "agent_id": "a1",
            "payload": {"agent_id": "a1", "name": "Agent One"},
        })
        assert result is not None

    async def test_emit_rejects_invalid_payload(self, bus: EventBus) -> None:
        adapter = GenericAdapter(bus)
        await adapter.attach()

        with pytest.raises(ValueError, match="Invalid payload"):
            await adapter.emit({
                "event_type": "agent_online",
                "payload": {},  # Missing required 'agent_id' and 'name'
            })

    async def test_emit_requires_event_type(self, bus: EventBus) -> None:
        adapter = GenericAdapter(bus)
        await adapter.attach()

        with pytest.raises(ValueError, match="event_type is required"):
            await adapter.emit({"payload": {"agent_id": "a1"}})

    async def test_event_builder_agent_lifecycle(self, bus: EventBus) -> None:
        received: list[dict[str, Any]] = []

        async def track(event: dict[str, Any]) -> None:
            received.append(event)

        bus.subscribe(track)
        adapter = GenericAdapter(bus)
        await adapter.attach()
        builder = adapter.event_builder()

        await builder.agent_online("a1", "Researcher", role="Senior")
        await builder.agent_busy("a1", task_id="t1")
        await builder.agent_idle("a1", previous_task_id="t1")
        await builder.agent_offline("a1", reason="Done")
        await asyncio.sleep(0.3)

        assert len(received) == 4
        types = [e["event_type"] for e in received]
        assert types == ["agent_online", "agent_busy", "agent_idle", "agent_offline"]

        # All events must pass schema validation
        for event in received:
            errors = validate_event(event)
            assert errors == [], f"{event['event_type']} failed: {errors}"

    async def test_event_builder_task_lifecycle(self, bus: EventBus) -> None:
        received: list[dict[str, Any]] = []

        async def track(event: dict[str, Any]) -> None:
            received.append(event)

        bus.subscribe(track)
        adapter = GenericAdapter(bus)
        await adapter.attach()
        builder = adapter.event_builder()

        await builder.task_created("t1", "Research papers", assigned_to="a1")
        await builder.task_started("t1", "a1")
        await builder.tool_called("a1", "web_search", {"query": "AI"})
        await builder.tool_completed("a1", "web_search", output="Results found")
        await builder.task_completed("t1", "a1", result="Done")
        await asyncio.sleep(0.3)

        assert len(received) == 5

        # All events must pass schema validation
        for event in received:
            errors = validate_event(event)
            assert errors == [], f"{event['event_type']} failed: {errors}"

    async def test_event_builder_communication(self, bus: EventBus) -> None:
        received: list[dict[str, Any]] = []

        async def track(event: dict[str, Any]) -> None:
            received.append(event)

        bus.subscribe(track)
        adapter = GenericAdapter(bus)
        await adapter.attach()
        builder = adapter.event_builder()

        await builder.message_sent("a1", "Hello!", to_agent="a2")
        await builder.delegation_requested("a1", "a2", reason="Help needed")
        await asyncio.sleep(0.3)

        assert len(received) == 2
        for event in received:
            errors = validate_event(event)
            assert errors == [], f"{event['event_type']} failed: {errors}"

    async def test_event_builder_task_failed(self, bus: EventBus) -> None:
        received: list[dict[str, Any]] = []

        async def track(event: dict[str, Any]) -> None:
            received.append(event)

        bus.subscribe(track)
        adapter = GenericAdapter(bus)
        await adapter.attach()
        builder = adapter.event_builder()

        await builder.task_failed("t1", "a1", "Connection timeout", error_type="TimeoutError")
        await asyncio.sleep(0.3)

        assert len(received) == 1
        assert received[0]["event_type"] == "task_failed"
        errors = validate_event(received[0])
        assert errors == []

    async def test_all_emitted_events_land_in_subscribers(self, bus: EventBus) -> None:
        """Property: any well-formed emit() should reach subscribers."""
        received: list[dict[str, Any]] = []

        async def track(event: dict[str, Any]) -> None:
            received.append(event)

        bus.subscribe(track)
        adapter = GenericAdapter(bus)
        await adapter.attach()
        builder = adapter.event_builder()

        # Emit a variety of events
        await builder.agent_online("a1", "Agent")
        await builder.task_created("t1", "Task")
        await builder.task_started("t1", "a1")
        await builder.tool_called("a1", "tool")
        await builder.tool_completed("a1", "tool")
        await builder.message_sent("a1", "msg")
        await builder.task_completed("t1", "a1")
        await builder.agent_offline("a1")
        await asyncio.sleep(0.3)

        # All 8 events should arrive
        assert len(received) == 8

    async def test_safe_emit_catches_errors(self, bus: EventBus) -> None:
        """Adapter errors must not propagate to framework code."""
        adapter = GenericAdapter(bus)
        await adapter.attach()

        # Emit with a bus that will error on the persist callback
        errors_logged: list[dict[str, Any]] = []

        async def track(event: dict[str, Any]) -> None:
            if event["event_type"] == "adapter_error":
                errors_logged.append(event)

        bus.subscribe(track)

        # safe_emit should not raise
        result = await adapter.safe_emit({
            "session_id": adapter.session_id,
            "agent_id": None,
            "event_type": "nonexistent_broken_type",
            "payload": {},
        })
        # The emit itself may fail validation, but safe_emit catches it
        # and emits adapter_error instead


class TestCrewAIAdapterContract:
    """Contract tests for CrewAI adapter (without actual CrewAI dependency)."""

    async def test_attach_with_mock_crew(self, bus: EventBus) -> None:
        from office_mcp.adapters.crewai import CrewAIAdapter

        received: list[dict[str, Any]] = []

        async def track(event: dict[str, Any]) -> None:
            received.append(event)

        bus.subscribe(track)
        adapter = CrewAIAdapter(bus)

        # Create mock crew with agents
        mock_crew = MagicMock()
        mock_agent_1 = MagicMock()
        mock_agent_1.role = "Researcher"
        mock_agent_1.department = None
        mock_agent_2 = MagicMock()
        mock_agent_2.role = "Writer"
        mock_agent_2.department = None
        mock_crew.agents = [mock_agent_1, mock_agent_2]

        await adapter.attach(mock_crew)
        await asyncio.sleep(0.3)

        assert adapter.is_attached
        # Should have emitted agent_online for both agents
        online_events = [e for e in received if e["event_type"] == "agent_online"]
        assert len(online_events) == 2

        # All emitted events must pass schema validation
        for event in received:
            errors = validate_event(event)
            assert errors == [], f"{event['event_type']} failed: {errors}"

        await adapter.detach()
        assert not adapter.is_attached


class TestLangGraphAdapterContract:
    """Contract tests for LangGraph adapter (without actual LangGraph dependency)."""

    async def test_attach_with_mock_graph(self, bus: EventBus) -> None:
        from office_mcp.adapters.langgraph import LangGraphAdapter

        received: list[dict[str, Any]] = []

        async def track(event: dict[str, Any]) -> None:
            received.append(event)

        bus.subscribe(track)
        adapter = LangGraphAdapter(bus)

        # Create mock graph with nodes
        mock_graph = MagicMock()
        mock_graph.nodes = {"node_a": MagicMock(), "node_b": MagicMock(), "node_c": MagicMock()}

        observed = await adapter.attach(mock_graph)
        await asyncio.sleep(0.3)

        assert adapter.is_attached
        assert observed is not None

        # Should have emitted agent_online for each node
        online_events = [e for e in received if e["event_type"] == "agent_online"]
        assert len(online_events) == 3

        for event in received:
            errors = validate_event(event)
            assert errors == [], f"{event['event_type']} failed: {errors}"

        await adapter.detach()
        await asyncio.sleep(0.3)

        offline_events = [e for e in received if e["event_type"] == "agent_offline"]
        assert len(offline_events) == 3


class TestAutoGenAdapterContract:
    """Contract tests for AutoGen adapter (without actual AutoGen dependency)."""

    async def test_attach_with_mock_agents(self, bus: EventBus) -> None:
        from office_mcp.adapters.autogen import AutoGenAdapter

        received: list[dict[str, Any]] = []

        async def track(event: dict[str, Any]) -> None:
            received.append(event)

        bus.subscribe(track)
        adapter = AutoGenAdapter(bus)

        # Create mock agents
        mock_agent_1 = MagicMock()
        mock_agent_1.name = "Assistant"
        mock_agent_1.description = "AI Assistant"
        mock_agent_1.register_reply = MagicMock()
        mock_agent_1.register_hook = MagicMock()

        mock_agent_2 = MagicMock()
        mock_agent_2.name = "Coder"
        mock_agent_2.description = "Code Writer"
        mock_agent_2.register_reply = MagicMock()
        mock_agent_2.register_hook = MagicMock()

        await adapter.attach(agents=[mock_agent_1, mock_agent_2])
        await asyncio.sleep(0.3)

        assert adapter.is_attached

        # Should have emitted agent_online for both
        online_events = [e for e in received if e["event_type"] == "agent_online"]
        assert len(online_events) == 2

        # Verify hooks were registered
        assert mock_agent_1.register_reply.called
        assert mock_agent_1.register_hook.called

        for event in received:
            errors = validate_event(event)
            assert errors == [], f"{event['event_type']} failed: {errors}"

        await adapter.detach()
        await asyncio.sleep(0.3)

        offline_events = [e for e in received if e["event_type"] == "agent_offline"]
        assert len(offline_events) == 2
