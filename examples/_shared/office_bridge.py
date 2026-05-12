"""Bridge a local `office_mcp` EventBus to a running AI Office backend.

Used by every example so framework adapters (LangGraphAdapter, CrewAIAdapter,
AutoGenAdapter, GenericAdapter) can run **out of process** from the engine
and still appear in the live virtual office.

Usage:
    from office_bridge import OfficeBridge

    async with OfficeBridge(api="http://localhost:8000",
                             name="My LangGraph run") as bridge:
        adapter = LangGraphAdapter(bridge.bus, session_id=bridge.session_id)
        observed = await adapter.attach(compiled_graph)
        await observed.ainvoke({"input": "..."})

    # Browser auto-shows http://localhost:3000/sessions/<bridge.session_id>
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from office_mcp.engine.event_bus import EventBus

logger = logging.getLogger(__name__)


class OfficeBridge:
    """Hold an EventBus whose `persist_callback` forwards every emitted event
    to the running backend over REST. Also creates the backend session for
    you and gives you the URL to open in the browser."""

    def __init__(
        self,
        api: str = "http://localhost:8000",
        name: str = "Example run",
        framework: str = "custom",
    ) -> None:
        self._api = api.rstrip("/")
        self._name = name
        self._framework = framework
        self.bus = EventBus()
        self.session_id: str = ""
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> OfficeBridge:
        self._client = httpx.AsyncClient(timeout=15.0)

        # Health gate so you fail fast if the backend isn't running
        try:
            r = await self._client.get(f"{self._api}/health")
            r.raise_for_status()
        except Exception as e:
            await self._client.aclose()
            raise RuntimeError(
                f"AI Office backend not reachable at {self._api}. "
                "Start it first — see examples/README.md."
            ) from e

        # Create a fresh session and grab its id
        r = await self._client.post(
            f"{self._api}/api/v1/sessions",
            json={"name": self._name, "framework": self._framework},
        )
        r.raise_for_status()
        self.session_id = r.json()["id"]

        # Wire forward-to-backend as the persist callback. EventBus calls this
        # for every emitted event after validation + sequence assignment, so
        # framework adapters that only know about the local bus end up
        # streaming straight into the live office UI.
        self.bus.set_persist_callback(self._forward)
        await self.bus.start()

        print(f"\n→ Session: {self.session_id}")
        print(f"→ Open:   http://localhost:3000/sessions/{self.session_id}")
        print(f"→ Replay: http://localhost:3000/sessions/{self.session_id}/replay\n")
        return self

    async def __aexit__(self, *exc: Any) -> None:
        try:
            await self.stop()
        finally:
            await self.bus.stop()
            if self._client is not None:
                await self._client.aclose()

    async def _forward(self, event: dict[str, Any]) -> None:
        """Persist callback — POST one event to backend's `/events` endpoint."""
        if self._client is None:
            return
        body = {
            "event_type": event["event_type"],
            "agent_id": event.get("agent_id"),
            "payload": event.get("payload", {}),
            "metadata": event.get("metadata", {}),
        }
        try:
            r = await self._client.post(
                f"{self._api}/api/v1/sessions/{self.session_id}/events",
                json=body,
            )
            if r.status_code >= 400:
                logger.warning(
                    "forward %s failed: %s %s",
                    event["event_type"], r.status_code, r.text,
                )
        except Exception:
            logger.exception("forward to backend failed")

    async def emit(
        self, event_type: str, agent_id: str | None, payload: dict[str, Any],
    ) -> None:
        """Emit an MCP event without touching a framework adapter.

        Convenience for examples that mix manual events (high-level lifecycle:
        agent_online / message_sent / approval_requested) with adapter-emitted
        framework events.
        """
        await self.bus.emit({
            "session_id": self.session_id,
            "agent_id": agent_id,
            "event_type": event_type,
            "payload": payload,
        })

    async def stop(self) -> None:
        if self._client is None or not self.session_id:
            return
        try:
            await self._client.post(
                f"{self._api}/api/v1/sessions/{self.session_id}/control",
                json={"action": "stop"},
            )
        except Exception:
            pass
