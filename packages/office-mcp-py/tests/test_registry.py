"""Tests for the Agent Registry."""

from __future__ import annotations

import pytest

from office_mcp.engine.registry import AgentRegistry


@pytest.fixture
def registry() -> AgentRegistry:
    return AgentRegistry()


class TestAgentRegistry:
    async def test_register_agent(self, registry: AgentRegistry) -> None:
        record = await registry.register_agent("s1", "a1", "Agent One", role="Researcher")
        assert record.agent_id == "a1"
        assert record.name == "Agent One"
        assert record.role == "Researcher"
        assert record.status == "online"

    async def test_get_agent(self, registry: AgentRegistry) -> None:
        await registry.register_agent("s1", "a1", "Agent One")
        record = await registry.get_agent("s1", "a1")
        assert record is not None
        assert record.name == "Agent One"

    async def test_get_agent_not_found(self, registry: AgentRegistry) -> None:
        record = await registry.get_agent("s1", "nonexistent")
        assert record is None

    async def test_list_agents(self, registry: AgentRegistry) -> None:
        await registry.register_agent("s1", "a1", "Agent One")
        await registry.register_agent("s1", "a2", "Agent Two")
        agents = await registry.list_agents("s1")
        assert len(agents) == 2

    async def test_list_agents_empty(self, registry: AgentRegistry) -> None:
        agents = await registry.list_agents("nonexistent")
        assert agents == []

    async def test_update_agent(self, registry: AgentRegistry) -> None:
        await registry.register_agent("s1", "a1", "Agent One")
        updated = await registry.update_agent("s1", "a1", status="busy")
        assert updated is not None
        assert updated.status == "busy"

    async def test_deregister_agent(self, registry: AgentRegistry) -> None:
        await registry.register_agent("s1", "a1", "Agent One")
        result = await registry.deregister_agent("s1", "a1")
        assert result is True
        assert await registry.get_agent("s1", "a1") is None

    async def test_agent_count(self, registry: AgentRegistry) -> None:
        await registry.register_agent("s1", "a1", "One")
        await registry.register_agent("s1", "a2", "Two")
        assert registry.agent_count("s1") == 2

    async def test_to_dict(self, registry: AgentRegistry) -> None:
        record = await registry.register_agent("s1", "a1", "Agent One", department="Research")
        d = record.to_dict()
        assert d["agent_id"] == "a1"
        assert d["department"] == "Research"
