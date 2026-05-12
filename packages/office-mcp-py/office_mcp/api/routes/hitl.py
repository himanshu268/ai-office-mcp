"""Human-in-the-Loop API routes — approvals, injections, polling."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1/hitl", tags=["hitl"])


# ── Request Models ────────────────────────────────────────────

class ApprovalRequestBody(BaseModel):
    """Create an approval request."""
    session_id: str
    agent_id: str
    action: str
    task_id: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)


class ApprovalResolveBody(BaseModel):
    """Resolve an approval."""
    decision: str = Field(pattern=r"^(approved|rejected|modified)$")
    modified_action: str | None = None
    resolved_by: str = "human"


class InjectBody(BaseModel):
    """Inject an instruction."""
    session_id: str
    agent_id: str
    message: str
    priority: str = "normal"
    metadata: dict[str, Any] = Field(default_factory=dict)


# ── Approval Routes ──────────────────────────────────────────

@router.get("/approvals")
async def list_approvals(
    request: Request,
    session_id: str | None = None,
) -> list[dict[str, Any]]:
    """List pending approval requests."""
    deps = request.app.state.deps
    pending = deps.hitl.approvals.get_pending(session_id)
    return [
        {
            "id": r.id,
            "session_id": r.session_id,
            "agent_id": r.agent_id,
            "task_id": r.task_id,
            "action": r.action,
            "context": r.context,
            "requested_at": r.requested_at.isoformat(),
            "status": r.status,
        }
        for r in pending
    ]


@router.post("/approvals")
async def create_approval(
    request: Request, body: ApprovalRequestBody,
) -> dict[str, Any]:
    """Create a new approval request and emit event."""
    deps = request.app.state.deps

    # Don't await — just queue it and emit the event
    req_id = None

    import uuid
    from datetime import datetime, timezone
    from office_mcp.engine.hitl import ApprovalRequest as AR

    req = AR(
        id=str(uuid.uuid4()),
        session_id=body.session_id,
        agent_id=body.agent_id,
        task_id=body.task_id,
        action=body.action,
        context=body.context,
        requested_at=datetime.now(timezone.utc),
    )
    deps.hitl.approvals._pending[req.id] = req

    # Emit approval_requested event
    await deps.event_bus.emit({
        "session_id": body.session_id,
        "agent_id": body.agent_id,
        "event_type": "approval_requested",
        "payload": {
            "approval_id": req.id,
            "agent_id": body.agent_id,
            "action": body.action,
            "task_id": body.task_id,
            "context": body.context,
        },
    })

    # Auto-pause session for critical approvals
    session = deps.state_manager.get_session(body.session_id)
    if session:
        deps.state_manager.update_session_status(body.session_id, "paused")
        if deps.redis:
            await deps.redis.set_pause_flag(body.session_id, True)
        deps.pause.set_local_flag(body.session_id, True)

    return {
        "id": req.id,
        "status": "pending",
        "session_paused": True,
    }


@router.post("/approvals/{approval_id}/resolve")
async def resolve_approval(
    request: Request, approval_id: str, body: ApprovalResolveBody,
) -> dict[str, Any]:
    """Resolve a pending approval."""
    deps = request.app.state.deps

    result = deps.hitl.resolve_approval(
        approval_id=approval_id,
        decision=body.decision,
        modified_action=body.modified_action,
        resolved_by=body.resolved_by,
    )

    if not result:
        raise HTTPException(status_code=404, detail="Approval not found")

    # Emit approval_resolved event
    await deps.event_bus.emit({
        "session_id": result.session_id,
        "agent_id": result.agent_id,
        "event_type": "approval_resolved",
        "payload": {
            "approval_id": result.id,
            "task_id": result.task_id,
            "decision": body.decision,
            "modified_action": body.modified_action,
            "resolved_by": body.resolved_by,
        },
    })

    # Resume session
    session = deps.state_manager.get_session(result.session_id)
    if session and session.status == "paused":
        deps.state_manager.update_session_status(result.session_id, "running")
        if deps.redis:
            await deps.redis.set_pause_flag(result.session_id, False)
        deps.pause.set_local_flag(result.session_id, False)
        deps.pause.signal_resume(result.session_id)

        await deps.event_bus.emit({
            "session_id": result.session_id,
            "agent_id": None,
            "event_type": "session_resumed",
            "payload": {"session_id": result.session_id, "resumed_by": "human"},
        })

    return {
        "id": result.id,
        "decision": result.decision,
        "session_resumed": True,
    }


@router.get("/approvals/{approval_id}")
async def get_approval(request: Request, approval_id: str) -> dict[str, Any]:
    """Get a specific approval."""
    deps = request.app.state.deps
    req = deps.hitl.approvals.get_approval(approval_id)
    if not req:
        raise HTTPException(status_code=404, detail="Approval not found")

    return {
        "id": req.id,
        "session_id": req.session_id,
        "agent_id": req.agent_id,
        "action": req.action,
        "status": req.status,
        "decision": req.decision,
        "requested_at": req.requested_at.isoformat(),
        "resolved_at": req.resolved_at.isoformat() if req.resolved_at else None,
    }


# ── Injection Routes ─────────────────────────────────────────

@router.post("/inject")
async def inject_instruction(
    request: Request, body: InjectBody,
) -> dict[str, Any]:
    """Inject an instruction for a specific agent."""
    deps = request.app.state.deps

    instruction = await deps.hitl.inject_instruction(
        session_id=body.session_id,
        agent_id=body.agent_id,
        message=body.message,
        priority=body.priority,
        metadata=body.metadata,
    )

    # Emit instruction_injected event (replay-visible)
    await deps.event_bus.emit({
        "session_id": body.session_id,
        "agent_id": body.agent_id,
        "event_type": "instruction_injected",
        "payload": {
            "instruction_id": instruction["id"],
            "agent_id": body.agent_id,
            "message": body.message,
            "priority": body.priority,
            "injected_by": "human",
            "metadata": body.metadata,
        },
    })

    return instruction


@router.get("/inject/poll/{session_id}/{agent_id}")
async def poll_instructions(
    request: Request, session_id: str, agent_id: str,
) -> dict[str, Any]:
    """Poll for pending instructions (non-blocking)."""
    deps = request.app.state.deps
    instruction = await deps.hitl.poll_instructions(session_id, agent_id)
    return {"instruction": instruction}


@router.get("/inject/history")
async def injection_history(
    request: Request,
    session_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Get injection history."""
    deps = request.app.state.deps
    return deps.hitl.injector.get_history(session_id, limit)
