"""E2E coverage across all 4 adapters via in-process EventBus.

These exercise each adapter's emission path end-to-end without needing
the real underlying framework installed (CrewAI, LangGraph, AutoGen).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from office_mcp.adapters.autogen import AutoGenAdapter
from office_mcp.adapters.crewai import CrewAIAdapter
from office_mcp.adapters.generic import GenericAdapter
from office_mcp.adapters.langgraph import LangGraphAdapter, ObservedGraph
from office_mcp.engine.event_bus import EventBus


@pytest.fixture
async def bus() -> EventBus:
    b = EventBus()
    await b.start()
    yield b  # type: ignore[misc]
    await b.stop()


async def test_generic_adapter_emits_full_lifecycle(bus: EventBus) -> None:
    seen: list[dict[str, Any]] = []

    async def _record(e: dict[str, Any]) -> None:
        seen.append(e)

    bus.subscribe(_record)

    adapter = GenericAdapter(bus, session_id="s-gen")
    await adapter.attach()
    builder = adapter.event_builder()

    await builder.agent_online("a1", "A1")
    await builder.task_created("t1", "Task")
    await builder.task_started("t1", "a1")
    await builder.tool_called("a1", "search", {"q": "x"})
    await builder.tool_completed("a1", "search", "ok")
    await builder.task_completed("t1", "a1", "done")
    await builder.agent_idle("a1")

    # Allow queue drain
    import asyncio
    await asyncio.sleep(0.1)

    types = [e["event_type"] for e in seen]
    assert "agent_online" in types
    assert "task_started" in types
    assert "tool_called" in types
    assert "task_completed" in types


async def test_crewai_adapter_attaches_without_crewai_installed(bus: EventBus) -> None:
    """When crewai is unavailable, adapter still registers agents from crew."""
    adapter = CrewAIAdapter(bus, session_id="s-crew")
    mock_crew = MagicMock()
    a1 = MagicMock(role="Researcher", department="Research")
    a2 = MagicMock(role="Analyst", department="Engineering")
    mock_crew.agents = [a1, a2]
    mock_crew.tasks = []

    seen: list[dict[str, Any]] = []

    async def _record(e: dict[str, Any]) -> None:
        seen.append(e)

    bus.subscribe(_record)

    await adapter.attach(mock_crew)

    import asyncio
    await asyncio.sleep(0.1)

    # Either crewai is installed (full attach) or we hit the fallback path
    # that emits agent_online for each crew member.
    assert adapter.is_attached
    if not _crewai_available():
        types = [e["event_type"] for e in seen]
        assert types.count("agent_online") == 2


async def test_langgraph_adapter_observed_graph_streams_events(bus: EventBus) -> None:
    seen: list[dict[str, Any]] = []

    async def _record(e: dict[str, Any]) -> None:
        seen.append(e)

    bus.subscribe(_record)

    adapter = LangGraphAdapter(bus, session_id="s-lg")

    mock_graph = MagicMock()
    mock_graph.nodes = {"node_a": MagicMock(), "node_b": MagicMock()}

    async def fake_astream(_input: Any, **_kw: Any):  # noqa: ANN401
        yield {"node_a": {"x": 1}}
        yield {"node_b": {"x": 2}}

    mock_graph.astream = fake_astream

    observed = await adapter.attach(mock_graph)
    assert isinstance(observed, ObservedGraph)
    await observed.ainvoke({})

    import asyncio
    await asyncio.sleep(0.1)

    types = [e["event_type"] for e in seen]
    # Must emit node-level task lifecycle for each graph step
    assert types.count("task_started") >= 2
    assert types.count("task_completed") >= 2


async def test_autogen_adapter_attaches_to_agents(bus: EventBus) -> None:
    seen: list[dict[str, Any]] = []

    async def _record(e: dict[str, Any]) -> None:
        seen.append(e)

    bus.subscribe(_record)

    adapter = AutoGenAdapter(bus, session_id="s-ag")
    a1 = MagicMock()
    a1.name = "Alice"
    a1.description = None
    a1.system_message = "You are Alice"
    a1.register_reply = MagicMock()
    a1.register_hook = MagicMock()
    a2 = MagicMock()
    a2.name = "Bob"
    a2.description = None
    a2.system_message = "You are Bob"
    a2.register_reply = MagicMock()
    a2.register_hook = MagicMock()

    await adapter.attach([a1, a2])

    import asyncio
    await asyncio.sleep(0.1)

    types = [e["event_type"] for e in seen]
    assert types.count("agent_online") == 2

    # Hooks registered on each agent
    assert a1.register_reply.called
    assert a2.register_reply.called


def _crewai_available() -> bool:
    try:
        import crewai  # noqa: F401
        return True
    except Exception:
        return False
