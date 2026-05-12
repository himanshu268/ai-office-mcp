"""Generic Python Adapter — manual event emission with schema validation.

Usage:
    from office_mcp.adapters.generic import GenericAdapter

    adapter = GenericAdapter(event_bus, session_id="my-session")
    builder = adapter.event_builder()

    await builder.agent_online("agent-1", "Researcher", role="Senior Researcher")
    await builder.task_started("task-1", "agent-1", title="Research papers")
    await builder.tool_called("agent-1", "web_search", {"query": "AI safety"})
    await builder.tool_completed("agent-1", "web_search", output="15 results")
    await builder.task_completed("task-1", "agent-1", result="Done")

    # Or raw emit:
    await adapter.emit({"event_type": "agent_online", "payload": {...}})
"""

from __future__ import annotations

import uuid
from typing import Any

from office_mcp.adapters.base import BaseAdapter
from office_mcp.engine.event_bus import EventBus
from office_mcp.engine.validator import validate_payload


class EventBuilder:
    """Fluent builder for common MCP event types.

    Reduces boilerplate without hiding the event contract.
    Each method emits the corresponding event immediately.
    """

    def __init__(self, adapter: GenericAdapter) -> None:
        self._adapter = adapter

    async def agent_online(
        self,
        agent_id: str,
        name: str,
        role: str | None = None,
        department: str | None = None,
        avatar: str | None = None,
    ) -> dict[str, Any] | None:
        """Emit agent_online event."""
        return await self._adapter.safe_emit(self._adapter._make_event(
            "agent_online", agent_id,
            {"agent_id": agent_id, "name": name, "role": role, "department": department, "avatar": avatar},
        ))

    async def agent_offline(self, agent_id: str, reason: str | None = None) -> dict[str, Any] | None:
        """Emit agent_offline event."""
        return await self._adapter.safe_emit(self._adapter._make_event(
            "agent_offline", agent_id,
            {"agent_id": agent_id, "reason": reason},
        ))

    async def agent_busy(self, agent_id: str, task_id: str | None = None) -> dict[str, Any] | None:
        """Emit agent_busy event."""
        return await self._adapter.safe_emit(self._adapter._make_event(
            "agent_busy", agent_id,
            {"agent_id": agent_id, "task_id": task_id},
        ))

    async def agent_idle(self, agent_id: str, previous_task_id: str | None = None) -> dict[str, Any] | None:
        """Emit agent_idle event."""
        return await self._adapter.safe_emit(self._adapter._make_event(
            "agent_idle", agent_id,
            {"agent_id": agent_id, "previous_task_id": previous_task_id},
        ))

    async def task_created(
        self,
        task_id: str,
        title: str,
        assigned_to: str | None = None,
        description: str | None = None,
        agent_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Emit task_created event."""
        return await self._adapter.safe_emit(self._adapter._make_event(
            "task_created", agent_id,
            {"task_id": task_id, "title": title, "assigned_to": assigned_to, "description": description},
        ))

    async def task_started(
        self, task_id: str, agent_id: str, title: str | None = None,
    ) -> dict[str, Any] | None:
        """Emit task_started event."""
        return await self._adapter.safe_emit(self._adapter._make_event(
            "task_started", agent_id,
            {"task_id": task_id, "agent_id": agent_id, "title": title},
        ))

    async def task_completed(
        self, task_id: str, agent_id: str, result: str | None = None, duration_ms: int | None = None,
    ) -> dict[str, Any] | None:
        """Emit task_completed event."""
        return await self._adapter.safe_emit(self._adapter._make_event(
            "task_completed", agent_id,
            {"task_id": task_id, "agent_id": agent_id, "result": result, "duration_ms": duration_ms},
        ))

    async def task_failed(
        self, task_id: str, agent_id: str, error: str, error_type: str | None = None,
    ) -> dict[str, Any] | None:
        """Emit task_failed event."""
        return await self._adapter.safe_emit(self._adapter._make_event(
            "task_failed", agent_id,
            {"task_id": task_id, "agent_id": agent_id, "error": error, "error_type": error_type},
        ))

    async def tool_called(
        self, agent_id: str, tool_name: str, tool_input: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Emit tool_called event."""
        invocation_id = str(uuid.uuid4())[:8]
        return await self._adapter.safe_emit(self._adapter._make_event(
            "tool_called", agent_id,
            {"agent_id": agent_id, "tool_name": tool_name, "tool_input": tool_input or {}, "invocation_id": invocation_id},
        ))

    async def tool_completed(
        self, agent_id: str, tool_name: str, output: Any = None, duration_ms: int | None = None,
    ) -> dict[str, Any] | None:
        """Emit tool_completed event."""
        return await self._adapter.safe_emit(self._adapter._make_event(
            "tool_completed", agent_id,
            {"agent_id": agent_id, "tool_name": tool_name, "output": output, "duration_ms": duration_ms},
        ))

    async def message_sent(
        self, from_agent: str, content: str, to_agent: str | None = None,
    ) -> dict[str, Any] | None:
        """Emit message_sent event."""
        return await self._adapter.safe_emit(self._adapter._make_event(
            "message_sent", from_agent,
            {"from_agent": from_agent, "to_agent": to_agent, "content": content},
        ))

    async def delegation_requested(
        self, from_agent: str, to_agent: str, task_id: str | None = None, reason: str | None = None,
    ) -> dict[str, Any] | None:
        """Emit delegation_requested event."""
        return await self._adapter.safe_emit(self._adapter._make_event(
            "delegation_requested", from_agent,
            {"from_agent": from_agent, "to_agent": to_agent, "task_id": task_id, "reason": reason},
        ))


class GenericAdapter(BaseAdapter):
    """Generic adapter for any Python agent system.

    No magic. User calls emit() directly or uses event_builder()
    for convenience. Events are validated against shared JSON Schema.
    """

    @property
    def adapter_name(self) -> str:
        return "generic"

    @property
    def framework_name(self) -> str:
        return "custom"

    async def attach(self, target: Any = None) -> None:
        """No-op for generic adapter — nothing to attach to."""
        self._attached = True

    async def detach(self) -> None:
        """No-op for generic adapter."""
        self._attached = False

    async def emit(self, event: dict[str, Any]) -> dict[str, Any] | None:
        """Emit a raw event. Validates payload against schema.

        Args:
            event: Must contain at minimum 'event_type' and 'payload'.
                   session_id is auto-filled from the adapter.

        Raises:
            ValueError: If payload fails schema validation.
        """
        event_type = event.get("event_type")
        payload = event.get("payload", {})

        if not event_type:
            raise ValueError("event_type is required")

        # Validate payload before emitting
        errors = validate_payload(event_type, payload)
        if errors:
            raise ValueError(f"Invalid payload for {event_type}: {'; '.join(errors)}")

        # Cooperative pause checkpoint — at every emit
        await self.check_pause(event.get("agent_id"))

        full_event = self._make_event(
            event_type=event_type,
            agent_id=event.get("agent_id"),
            payload=payload,
            metadata=event.get("metadata"),
        )
        return await self.safe_emit(full_event)

    def event_builder(self) -> EventBuilder:
        """Get a fluent event builder for convenience."""
        return EventBuilder(self)
