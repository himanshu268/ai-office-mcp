"""MCP Event Bus — async pub/sub with backpressure and persistence."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine

from office_mcp.engine.sequence import SequenceGenerator
from office_mcp.engine.validator import (
    DROPABLE_EVENT_TYPES,
    UNDROPABLE_EVENT_TYPES,
    validate_event,
)

logger = logging.getLogger(__name__)

# Type alias for subscriber callbacks
SubscriberCallback = Callable[[dict[str, Any]], Coroutine[Any, Any, None]]


class EventBus:
    """Async event bus with schema validation, sequencing, and backpressure.

    Events flow: emit() → validate → sequence → queue → route to subscribers → persist.
    """

    def __init__(
        self,
        max_queue_size: int = 1000,
        block_timeout: float = 5.0,
    ) -> None:
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=max_queue_size)
        self._subscribers: dict[str, dict[str, SubscriberCallback]] = defaultdict(dict)
        self._global_subscribers: dict[str, SubscriberCallback] = {}
        self._sequence = SequenceGenerator()
        self._block_timeout = block_timeout
        self._running = False
        self._processor_task: asyncio.Task[None] | None = None
        self._persist_callback: SubscriberCallback | None = None
        self._redis_callback: SubscriberCallback | None = None
        self._drop_count: int = 0

    async def start(self) -> None:
        """Start the background queue processor."""
        if self._running:
            return
        self._running = True
        self._processor_task = asyncio.create_task(self._process_queue())
        logger.info("EventBus started")

    async def stop(self) -> None:
        """Stop the background queue processor."""
        self._running = False
        if self._processor_task:
            self._processor_task.cancel()
            try:
                await self._processor_task
            except asyncio.CancelledError:
                pass
        logger.info("EventBus stopped")

    def set_persist_callback(self, callback: SubscriberCallback) -> None:
        """Set the callback for persisting events to PostgreSQL."""
        self._persist_callback = callback

    def set_redis_callback(self, callback: SubscriberCallback) -> None:
        """Set the callback for publishing events to Redis."""
        self._redis_callback = callback

    async def emit(self, event: dict[str, Any]) -> dict[str, Any]:
        """Emit an event through the bus.

        Validates against JSON Schema, assigns sequence number, and queues for
        delivery to subscribers and persistence.

        Returns the enriched event (with event_id, sequence_number, timestamp).
        Raises ValueError if event is invalid.
        """
        # Fill in defaults
        if "event_id" not in event:
            event["event_id"] = str(uuid.uuid4())
        if "timestamp" not in event:
            event["timestamp"] = datetime.now(timezone.utc).isoformat()
        if "metadata" not in event:
            event["metadata"] = {}

        # Validate
        errors = validate_event(event)
        if errors:
            raise ValueError(f"Invalid event: {'; '.join(errors)}")

        # Assign sequence number
        session_id = event["session_id"]
        agent_id = event.get("agent_id") or "__session__"
        seq = await self._sequence.next(session_id, agent_id)
        event["sequence_number"] = seq

        # Queue with backpressure
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            await self._handle_backpressure(event)

        return event

    async def _handle_backpressure(self, event: dict[str, Any]) -> None:
        """Handle queue full: drop low-priority events or block."""
        event_type = event["event_type"]

        if event_type in UNDROPABLE_EVENT_TYPES:
            # Must deliver — block with timeout
            try:
                await asyncio.wait_for(
                    self._queue.put(event), timeout=self._block_timeout
                )
            except asyncio.TimeoutError:
                # Even after waiting, force it through by dropping droppable events
                logger.error("Queue blocked for %ss on critical event %s", self._block_timeout, event_type)
                await self._queue.put(event)
        else:
            # Droppable event — log and count
            self._drop_count += 1
            logger.warning(
                "Dropping %s event due to backpressure (total dropped: %d)",
                event_type,
                self._drop_count,
            )
            # Periodically emit backpressure_drop event
            if self._drop_count % 10 == 0:
                await self._emit_backpressure_drop(event["session_id"])

    async def _emit_backpressure_drop(self, session_id: str) -> None:
        """Emit a backpressure_drop event to record drops."""
        drop_event: dict[str, Any] = {
            "event_id": str(uuid.uuid4()),
            "session_id": session_id,
            "agent_id": None,
            "event_type": "backpressure_drop",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": {
                "count": self._drop_count,
                "event_types_dropped": DROPABLE_EVENT_TYPES,
            },
            "metadata": {},
        }
        # Force directly to subscribers, bypass queue
        await self._route_event(drop_event)

    def subscribe(
        self,
        callback: SubscriberCallback,
        event_type: str | None = None,
    ) -> str:
        """Subscribe to events. Returns subscription_id.

        Args:
            callback: Async function called with each matching event.
            event_type: If None, subscribes to ALL event types.
        """
        sub_id = str(uuid.uuid4())
        if event_type is None:
            self._global_subscribers[sub_id] = callback
        else:
            self._subscribers[event_type][sub_id] = callback
        logger.debug("Subscriber %s registered for %s", sub_id, event_type or "ALL")
        return sub_id

    def unsubscribe(self, subscription_id: str) -> bool:
        """Remove a subscription. Returns True if found and removed."""
        if subscription_id in self._global_subscribers:
            del self._global_subscribers[subscription_id]
            return True
        for event_type_subs in self._subscribers.values():
            if subscription_id in event_type_subs:
                del event_type_subs[subscription_id]
                return True
        return False

    async def _process_queue(self) -> None:
        """Background task: consume events from queue and route them."""
        while self._running:
            try:
                event = await asyncio.wait_for(self._queue.get(), timeout=1.0)
                await self._route_event(event)
                self._queue.task_done()
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Error processing event")

    async def _route_event(self, event: dict[str, Any]) -> None:
        """Route an event to all matching subscribers + persistence."""
        event_type = event["event_type"]

        # Notify type-specific subscribers
        for callback in list(self._subscribers.get(event_type, {}).values()):
            try:
                await callback(event)
            except Exception:
                logger.exception("Subscriber error for event %s", event_type)

        # Notify global subscribers
        for callback in list(self._global_subscribers.values()):
            try:
                await callback(event)
            except Exception:
                logger.exception("Global subscriber error for event %s", event_type)

        # Persist to PostgreSQL
        if self._persist_callback:
            try:
                await self._persist_callback(event)
            except Exception:
                logger.exception("Persistence error for event %s", event["event_id"])

        # Publish to Redis
        if self._redis_callback:
            try:
                await self._redis_callback(event)
            except Exception:
                logger.exception("Redis publish error for event %s", event["event_id"])

    @property
    def queue_size(self) -> int:
        """Current number of events in the queue."""
        return self._queue.qsize()

    @property
    def drop_count(self) -> int:
        """Total number of events dropped due to backpressure."""
        return self._drop_count
