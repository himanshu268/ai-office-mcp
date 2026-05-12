"""Human-in-the-Loop (HITL) engine — approval gates, injection, pause/resume."""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)


@dataclass
class ApprovalRequest:
    """A pending approval request."""
    id: str
    session_id: str
    agent_id: str
    task_id: str | None
    action: str
    context: dict[str, Any]
    requested_at: datetime
    status: str = "pending"  # "pending" | "approved" | "rejected" | "modified" | "timeout"
    decision: str | None = None
    modified_action: str | None = None
    resolved_at: datetime | None = None
    resolved_by: str | None = None


class ApprovalGate:
    """Manages approval requests with async wait/notify.

    When an agent requests approval, the gate:
    1. Emits approval_requested event
    2. Pauses the session (optional)
    3. Returns a Future that resolves when human decides
    """

    def __init__(self) -> None:
        self._pending: dict[str, ApprovalRequest] = {}
        self._futures: dict[str, asyncio.Future[ApprovalRequest]] = {}
        self._callbacks: list[Callable[[ApprovalRequest], Awaitable[None]]] = []
        self._timeout_seconds = 300  # 5 min default

    def on_approval(self, callback: Callable[[ApprovalRequest], Awaitable[None]]) -> None:
        """Register callback for new approval requests."""
        self._callbacks.append(callback)

    async def request_approval(
        self,
        session_id: str,
        agent_id: str,
        action: str,
        task_id: str | None = None,
        context: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> ApprovalRequest:
        """Request human approval. Blocks until resolved or timeout.

        Returns the resolved ApprovalRequest with decision.
        """
        req = ApprovalRequest(
            id=str(uuid.uuid4()),
            session_id=session_id,
            agent_id=agent_id,
            task_id=task_id,
            action=action,
            context=context or {},
            requested_at=datetime.now(timezone.utc),
        )

        loop = asyncio.get_event_loop()
        future: asyncio.Future[ApprovalRequest] = loop.create_future()

        self._pending[req.id] = req
        self._futures[req.id] = future

        # Notify callbacks
        for cb in self._callbacks:
            try:
                await cb(req)
            except Exception:
                logger.exception("Approval callback error")

        logger.info("Approval requested: %s (agent=%s, action=%s)", req.id, agent_id, action)

        # Wait for resolution with timeout
        try:
            result = await asyncio.wait_for(
                future, timeout=timeout or self._timeout_seconds
            )
            return result
        except asyncio.TimeoutError:
            req.status = "timeout"
            req.resolved_at = datetime.now(timezone.utc)
            self._cleanup(req.id)
            logger.warning("Approval timeout: %s", req.id)
            return req

    def resolve(
        self,
        approval_id: str,
        decision: str,
        modified_action: str | None = None,
        resolved_by: str = "human",
    ) -> ApprovalRequest | None:
        """Resolve a pending approval.

        Args:
            approval_id: The approval request ID.
            decision: "approved", "rejected", or "modified".
            modified_action: The new action if decision is "modified".
            resolved_by: Who resolved it ("human" or user ID).
        """
        req = self._pending.get(approval_id)
        if not req:
            logger.warning("Approval not found: %s", approval_id)
            return None

        req.status = decision
        req.decision = decision
        req.modified_action = modified_action
        req.resolved_at = datetime.now(timezone.utc)
        req.resolved_by = resolved_by

        # Resolve the future
        future = self._futures.get(approval_id)
        if future and not future.done():
            future.set_result(req)

        self._cleanup(approval_id)
        logger.info("Approval resolved: %s → %s", approval_id, decision)
        return req

    def get_pending(self, session_id: str | None = None) -> list[ApprovalRequest]:
        """Get all pending approvals, optionally filtered by session."""
        reqs = list(self._pending.values())
        if session_id:
            reqs = [r for r in reqs if r.session_id == session_id]
        return [r for r in reqs if r.status == "pending"]

    def get_approval(self, approval_id: str) -> ApprovalRequest | None:
        """Get a specific approval by ID."""
        return self._pending.get(approval_id)

    def _cleanup(self, approval_id: str) -> None:
        """Remove resolved approval from pending."""
        self._pending.pop(approval_id, None)
        self._futures.pop(approval_id, None)

    @property
    def pending_count(self) -> int:
        return len([r for r in self._pending.values() if r.status == "pending"])


class InstructionInjector:
    """Allows humans to inject instructions into agent workflows.

    Instructions are queued per-agent and consumed by adapters
    when the agent polls for next action.
    """

    def __init__(self) -> None:
        self._queues: dict[str, asyncio.Queue[dict[str, Any]]] = {}
        self._history: list[dict[str, Any]] = []

    async def inject(
        self,
        session_id: str,
        agent_id: str,
        message: str,
        priority: str = "normal",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Inject an instruction for a specific agent.

        The instruction is queued and will be consumed by the
        agent's adapter on the next poll.
        """
        instruction = {
            "id": str(uuid.uuid4()),
            "session_id": session_id,
            "agent_id": agent_id,
            "message": message,
            "priority": priority,
            "injected_at": datetime.now(timezone.utc).isoformat(),
            "metadata": metadata or {},
        }

        key = f"{session_id}:{agent_id}"
        if key not in self._queues:
            self._queues[key] = asyncio.Queue(maxsize=100)

        await self._queues[key].put(instruction)
        self._history.append(instruction)
        logger.info("Instruction injected for %s: %s", agent_id, message[:50])
        return instruction

    async def poll(self, session_id: str, agent_id: str) -> dict[str, Any] | None:
        """Poll for pending instructions (non-blocking)."""
        key = f"{session_id}:{agent_id}"
        queue = self._queues.get(key)
        if not queue or queue.empty():
            return None
        try:
            return queue.get_nowait()
        except asyncio.QueueEmpty:
            return None

    async def poll_blocking(
        self, session_id: str, agent_id: str, timeout: float = 30.0
    ) -> dict[str, Any] | None:
        """Poll with blocking wait."""
        key = f"{session_id}:{agent_id}"
        if key not in self._queues:
            self._queues[key] = asyncio.Queue(maxsize=100)

        try:
            return await asyncio.wait_for(self._queues[key].get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    def get_history(
        self, session_id: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Get injection history."""
        history = self._history
        if session_id:
            history = [h for h in history if h["session_id"] == session_id]
        return history[-limit:]


class HITLEngine:
    """Combined HITL engine — wraps approval gate and instruction injector."""

    def __init__(self) -> None:
        self.approvals = ApprovalGate()
        self.injector = InstructionInjector()

    async def request_approval(self, **kwargs: Any) -> ApprovalRequest:
        return await self.approvals.request_approval(**kwargs)

    def resolve_approval(self, **kwargs: Any) -> ApprovalRequest | None:
        return self.approvals.resolve(**kwargs)

    async def inject_instruction(self, **kwargs: Any) -> dict[str, Any]:
        return await self.injector.inject(**kwargs)

    async def poll_instructions(self, session_id: str, agent_id: str) -> dict[str, Any] | None:
        return await self.injector.poll(session_id, agent_id)
