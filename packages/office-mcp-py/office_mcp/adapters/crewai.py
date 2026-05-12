"""CrewAI Adapter — hooks into crewai.events callback system.

Usage:
    from office_mcp.adapters.crewai import CrewAIAdapter

    adapter = CrewAIAdapter(event_bus)
    await adapter.attach(crew)
    result = crew.kickoff()
    await adapter.detach()

Integration points (no monkey-patching):
    - CrewKickoffStartedEvent  → agent_online + session_started
    - TaskStartedEvent         → task_started + agent_busy
    - TaskCompletedEvent       → task_completed + agent_idle
    - ToolUsageStartedEvent    → tool_called (or delegation_requested if delegation)
    - ToolUsageFinishedEvent   → tool_completed
    - AgentExecutionErrorEvent → task_failed
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from office_mcp.adapters.base import BaseAdapter
from office_mcp.engine.event_bus import EventBus

logger = logging.getLogger(__name__)


class CrewAIAdapter(BaseAdapter):
    """Adapter for CrewAI framework.

    Hooks into CrewAI's event system via crewai.events listeners.
    All callbacks are wrapped in try/except to never crash the crew.
    """

    def __init__(self, event_bus: EventBus, session_id: str | None = None) -> None:
        super().__init__(event_bus, session_id)
        self._listeners: list[Any] = []
        self._agent_map: dict[str, str] = {}  # crewai agent hash → agent_id
        self._task_map: dict[str, str] = {}   # crewai task hash → task_id
        self._loop: asyncio.AbstractEventLoop | None = None

    @property
    def adapter_name(self) -> str:
        return "crewai"

    @property
    def framework_name(self) -> str:
        return "crewai"

    def _run_async(self, coro: Any) -> None:
        """Run an async coroutine from a sync callback safely."""
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, self._loop)
        else:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.run_coroutine_threadsafe(coro, loop)
                else:
                    loop.run_until_complete(coro)
            except RuntimeError:
                asyncio.run(coro)

    async def attach(self, crew: Any) -> None:
        """Attach to a CrewAI Crew object.

        Registers event listeners for the full crew lifecycle.
        """
        self._loop = asyncio.get_event_loop()

        try:
            from crewai.utilities.events import crewai_event_bus
            from crewai.utilities.events.event_types import (
                AgentExecutionCompletedEvent,
                AgentExecutionErrorEvent,
                AgentExecutionStartedEvent,
                CrewKickoffStartedEvent,
                CrewKickoffCompletedEvent,
                TaskCompletedEvent,
                TaskStartedEvent,
                ToolUsageFinishedEvent,
                ToolUsageStartedEvent,
            )
        except ImportError:
            logger.warning("CrewAI not installed. Install with: pip install crewai")
            # Register agents from crew object if available
            if hasattr(crew, "agents"):
                for i, agent in enumerate(crew.agents):
                    agent_id = getattr(agent, "role", f"agent-{i}").lower().replace(" ", "-")
                    name = getattr(agent, "role", f"Agent {i}")
                    self._agent_map[str(id(agent))] = agent_id
                    await self.safe_emit(self._make_event(
                        "agent_online", agent_id,
                        {"agent_id": agent_id, "name": name, "role": getattr(agent, "role", None), "department": getattr(agent, "department", None)},
                    ))
            self._attached = True
            return

        # Map crew agents to MCP agent IDs
        if hasattr(crew, "agents"):
            for i, agent in enumerate(crew.agents):
                agent_id = getattr(agent, "role", f"agent-{i}").lower().replace(" ", "-")
                self._agent_map[str(id(agent))] = agent_id

        # Map crew tasks to MCP task IDs
        if hasattr(crew, "tasks"):
            for task in crew.tasks:
                task_id = str(uuid.uuid4())[:8]
                self._task_map[str(id(task))] = task_id

        # ── Register event listeners ──────────────────────────

        @crewai_event_bus.on(CrewKickoffStartedEvent)
        def on_kickoff_started(source: Any, event: Any) -> None:
            async def _handle() -> None:
                # Emit session_started
                await self.safe_emit(self._make_event(
                    "session_started", None,
                    {"session_id": self._session_id, "framework": "crewai", "name": getattr(crew, "name", "CrewAI Crew")},
                ))
                # Emit agent_online for each agent
                if hasattr(crew, "agents"):
                    for agent in crew.agents:
                        aid = self._agent_map.get(str(id(agent)), "unknown")
                        await self.safe_emit(self._make_event(
                            "agent_online", aid,
                            {"agent_id": aid, "name": getattr(agent, "role", aid), "role": getattr(agent, "role", None)},
                        ))
            self._run_async(_handle())
        self._listeners.append(("CrewKickoffStartedEvent", on_kickoff_started))

        @crewai_event_bus.on(CrewKickoffCompletedEvent)
        def on_kickoff_completed(source: Any, event: Any) -> None:
            async def _handle() -> None:
                # Emit agent_offline for each agent
                if hasattr(crew, "agents"):
                    for agent in crew.agents:
                        aid = self._agent_map.get(str(id(agent)), "unknown")
                        await self.safe_emit(self._make_event(
                            "agent_offline", aid,
                            {"agent_id": aid, "reason": "Crew completed"},
                        ))
                await self.safe_emit(self._make_event(
                    "session_completed", None,
                    {"session_id": self._session_id},
                ))
            self._run_async(_handle())
        self._listeners.append(("CrewKickoffCompletedEvent", on_kickoff_completed))

        @crewai_event_bus.on(TaskStartedEvent)
        def on_task_started(source: Any, event: Any) -> None:
            async def _handle() -> None:
                task = getattr(event, "task", None)
                agent = getattr(event, "agent", None)
                task_id = self._task_map.get(str(id(task)), str(uuid.uuid4())[:8]) if task else str(uuid.uuid4())[:8]
                agent_id = self._agent_map.get(str(id(agent)), "unknown") if agent else "unknown"
                title = getattr(task, "description", "Unknown task")[:100] if task else "Unknown task"

                # Cooperative pause checkpoint — between tasks
                await self.check_pause(agent_id)

                await self.safe_emit(self._make_event(
                    "task_started", agent_id,
                    {"task_id": task_id, "agent_id": agent_id, "title": title},
                ))
                await self.safe_emit(self._make_event(
                    "agent_busy", agent_id,
                    {"agent_id": agent_id, "task_id": task_id},
                ))
            self._run_async(_handle())
        self._listeners.append(("TaskStartedEvent", on_task_started))

        @crewai_event_bus.on(TaskCompletedEvent)
        def on_task_completed(source: Any, event: Any) -> None:
            async def _handle() -> None:
                task = getattr(event, "task", None)
                agent = getattr(event, "agent", None)
                task_id = self._task_map.get(str(id(task)), "unknown") if task else "unknown"
                agent_id = self._agent_map.get(str(id(agent)), "unknown") if agent else "unknown"
                result = str(getattr(event, "output", ""))[:500]

                await self.safe_emit(self._make_event(
                    "task_completed", agent_id,
                    {"task_id": task_id, "agent_id": agent_id, "result": result},
                ))
                await self.safe_emit(self._make_event(
                    "agent_idle", agent_id,
                    {"agent_id": agent_id, "previous_task_id": task_id},
                ))
            self._run_async(_handle())
        self._listeners.append(("TaskCompletedEvent", on_task_completed))

        @crewai_event_bus.on(ToolUsageStartedEvent)
        def on_tool_started(source: Any, event: Any) -> None:
            async def _handle() -> None:
                agent = getattr(event, "agent", None)
                agent_id = self._agent_map.get(str(id(agent)), "unknown") if agent else "unknown"
                tool_name = getattr(event, "tool_name", "unknown")
                tool_input = getattr(event, "tool_input", {})

                # Cooperative pause checkpoint — between agent turns
                await self.check_pause(agent_id)

                # Detect delegation
                if tool_name == "Delegate work to coworker":
                    target_str = str(tool_input) if tool_input else ""
                    # Try to extract target agent
                    to_agent = "unknown"
                    for aid_key, aid_val in self._agent_map.items():
                        if aid_val in target_str:
                            to_agent = aid_val
                            break

                    await self.safe_emit(self._make_event(
                        "delegation_requested", agent_id,
                        {"from_agent": agent_id, "to_agent": to_agent, "reason": target_str[:200]},
                    ))
                else:
                    await self.safe_emit(self._make_event(
                        "tool_called", agent_id,
                        {"agent_id": agent_id, "tool_name": tool_name, "tool_input": tool_input if isinstance(tool_input, dict) else {}},
                    ))
            self._run_async(_handle())
        self._listeners.append(("ToolUsageStartedEvent", on_tool_started))

        @crewai_event_bus.on(ToolUsageFinishedEvent)
        def on_tool_finished(source: Any, event: Any) -> None:
            async def _handle() -> None:
                agent = getattr(event, "agent", None)
                agent_id = self._agent_map.get(str(id(agent)), "unknown") if agent else "unknown"
                tool_name = getattr(event, "tool_name", "unknown")

                if tool_name != "Delegate work to coworker":
                    output = str(getattr(event, "output", ""))[:500]
                    await self.safe_emit(self._make_event(
                        "tool_completed", agent_id,
                        {"agent_id": agent_id, "tool_name": tool_name, "output": output},
                    ))
            self._run_async(_handle())
        self._listeners.append(("ToolUsageFinishedEvent", on_tool_finished))

        @crewai_event_bus.on(AgentExecutionErrorEvent)
        def on_agent_error(source: Any, event: Any) -> None:
            async def _handle() -> None:
                agent = getattr(event, "agent", None)
                agent_id = self._agent_map.get(str(id(agent)), "unknown") if agent else "unknown"
                error = str(getattr(event, "error", "Unknown error"))

                await self.safe_emit(self._make_event(
                    "task_failed", agent_id,
                    {"task_id": "unknown", "agent_id": agent_id, "error": error},
                ))
            self._run_async(_handle())
        self._listeners.append(("AgentExecutionErrorEvent", on_agent_error))

        self._attached = True
        logger.info("CrewAI adapter attached to crew with %d agents", len(self._agent_map))

    async def detach(self) -> None:
        """Detach all event listeners."""
        # Note: CrewAI doesn't provide a clean way to remove listeners,
        # but clearing our references prevents memory leaks
        self._listeners.clear()
        self._agent_map.clear()
        self._task_map.clear()
        self._attached = False
        logger.info("CrewAI adapter detached")
