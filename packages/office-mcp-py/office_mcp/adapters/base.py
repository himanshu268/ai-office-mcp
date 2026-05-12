"""Base adapter — common interface for all framework adapters."""

from __future__ import annotations

import logging
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

from office_mcp.engine.event_bus import EventBus
from office_mcp.engine.hitl import HITLEngine
from office_mcp.engine.pause import PauseChecker, get_pause_checker

logger = logging.getLogger(__name__)


class BaseAdapter(ABC):
    """Abstract base for all framework adapters.

    Provides common event emission helpers. Subclasses implement
    framework-specific attachment logic.

    Key rule: adapter exceptions must NEVER propagate into framework code.
    If emission fails, catch the exception, log it, and emit adapter_error.
    """

    def __init__(
        self,
        event_bus: EventBus,
        session_id: str | None = None,
        pause_checker: PauseChecker | None = None,
        hitl: HITLEngine | None = None,
    ) -> None:
        self._event_bus = event_bus
        self._session_id = session_id or str(uuid.uuid4())
        self._attached = False
        self._pause_checker = pause_checker or get_pause_checker()
        self._hitl = hitl

    def set_hitl(self, hitl: HITLEngine) -> None:
        """Wire the HITLEngine so the adapter can poll for injected instructions."""
        self._hitl = hitl

    async def poll_instructions(self, agent_id: str) -> dict[str, Any] | None:
        """Pull next pending human instruction for this agent (non-blocking)."""
        if self._hitl is None:
            return None
        return await self._hitl.poll_instructions(self._session_id, agent_id)

    async def check_pause(self, agent_id: str | None = None) -> None:
        """Cooperative pause checkpoint — call at safe framework boundaries.

        Blocks while session paused. Raises PauseRequested if force-pause
        is enabled for this session.
        """
        await self._pause_checker.check(self._session_id, agent_id)

    def check_pause_sync(
        self,
        agent_id: str | None = None,
        loop: Any = None,
    ) -> None:
        """Sync wrapper for adapters whose hooks aren't async (e.g. AutoGen).

        Schedules the async checkpoint on the running event loop and
        blocks the calling thread until it returns.
        """
        import asyncio
        target_loop = loop
        if target_loop is None:
            try:
                target_loop = asyncio.get_event_loop()
            except RuntimeError:
                return
        if not target_loop.is_running():
            return
        fut = asyncio.run_coroutine_threadsafe(
            self.check_pause(agent_id), target_loop,
        )
        try:
            fut.result(timeout=3600)
        except Exception:
            logger.exception("check_pause_sync failed")

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def is_attached(self) -> bool:
        return self._attached

    async def safe_emit(self, event: dict[str, Any]) -> dict[str, Any] | None:
        """Emit an event, catching any errors to avoid crashing the framework.

        On failure, emits an adapter_error event and returns None.
        """
        try:
            return await self._event_bus.emit(event)
        except Exception as exc:
            logger.exception("Adapter emission failed for %s", event.get("event_type"))
            try:
                await self._event_bus.emit({
                    "session_id": self._session_id,
                    "agent_id": None,
                    "event_type": "adapter_error",
                    "payload": {
                        "error": str(exc),
                        "error_type": type(exc).__name__,
                        "original_payload": event.get("payload", {}),
                        "adapter": self.adapter_name,
                    },
                })
            except Exception:
                logger.exception("Failed to emit adapter_error event")
            return None

    def _make_event(
        self,
        event_type: str,
        agent_id: str | None,
        payload: dict[str, Any],
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Build an event dict with standard fields."""
        return {
            "session_id": self._session_id,
            "agent_id": agent_id,
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": payload,
            "metadata": {
                "adapter": self.adapter_name,
                "framework": self.framework_name,
                **(metadata or {}),
            },
        }

    @property
    @abstractmethod
    def adapter_name(self) -> str:
        """Unique adapter identifier."""
        ...

    @property
    @abstractmethod
    def framework_name(self) -> str:
        """Framework name for metadata."""
        ...

    @abstractmethod
    async def attach(self, target: Any) -> None:
        """Attach the adapter to a framework object."""
        ...

    @abstractmethod
    async def detach(self) -> None:
        """Detach the adapter, removing all hooks."""
        ...
