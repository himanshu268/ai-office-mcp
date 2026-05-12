"""Control & Replay routes — pause/resume, timeline, failures, export/import."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1/sessions/{session_id}", tags=["control"])


# ── Request Models ────────────────────────────────────────────

class ControlRequest(BaseModel):
    action: str = Field(pattern=r"^(pause|resume|stop)$")


class InjectRequest(BaseModel):
    agent_id: str
    message: str


class ApprovalRequest(BaseModel):
    decision: str = Field(pattern=r"^(approved|rejected|modified)$")
    modified_action: str | None = None


# ── Control Routes ────────────────────────────────────────────

@router.post("/control")
async def session_control(
    request: Request, session_id: str, body: ControlRequest,
) -> dict[str, str]:
    """Pause, resume, or stop a session."""
    deps = request.app.state.deps
    session = deps.state_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    action = body.action

    if action == "pause":
        deps.state_manager.update_session_status(session_id, "paused")
        if deps.redis:
            await deps.redis.set_pause_flag(session_id, True)
        deps.pause.set_local_flag(session_id, True)
        await deps.event_bus.emit({
            "session_id": session_id,
            "agent_id": None,
            "event_type": "session_paused",
            "payload": {"session_id": session_id, "reason": "User paused", "paused_by": "human"},
        })
    elif action == "resume":
        deps.state_manager.update_session_status(session_id, "running")
        if deps.redis:
            await deps.redis.set_pause_flag(session_id, False)
        deps.pause.set_local_flag(session_id, False)
        deps.pause.signal_resume(session_id)
        await deps.event_bus.emit({
            "session_id": session_id,
            "agent_id": None,
            "event_type": "session_resumed",
            "payload": {"session_id": session_id, "resumed_by": "human"},
        })
    elif action == "stop":
        deps.state_manager.update_session_status(session_id, "completed")
        if deps.postgres:
            await deps.postgres.update_session_status(session_id, "completed")
        await deps.event_bus.emit({
            "session_id": session_id,
            "agent_id": None,
            "event_type": "session_completed",
            "payload": {"session_id": session_id},
        })

    return {"status": "ok", "action": action}


# ── Timeline Routes ──────────────────────────────────────────

@router.get("/timeline")
async def get_timeline(
    request: Request,
    session_id: str,
    agent_id: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    limit: int = 1000,
) -> list[dict[str, Any]]:
    """Get full timeline with optional filters."""
    deps = request.app.state.deps
    if not deps.recorder:
        raise HTTPException(status_code=503, detail="Recorder not available")

    return await deps.recorder.get_timeline(
        session_id=session_id,
        agent_id=agent_id,
        start_time=start_time,
        end_time=end_time,
        limit=limit,
    )


@router.get("/failures")
async def get_failures(request: Request, session_id: str) -> list[dict[str, Any]]:
    """Get all failure events for a session."""
    deps = request.app.state.deps
    if not deps.recorder:
        raise HTTPException(status_code=503, detail="Recorder not available")

    return await deps.recorder.get_failures(session_id)


# ── Task Routes ──────────────────────────────────────────────

@router.get("/tasks")
async def get_tasks(request: Request, session_id: str) -> list[dict[str, Any]]:
    """Get task board state — all task events for the session."""
    deps = request.app.state.deps
    if not deps.recorder:
        raise HTTPException(status_code=503, detail="Recorder not available")

    return await deps.recorder.get_timeline(
        session_id=session_id,
        event_types=["task_created", "task_started", "task_completed", "task_failed"],
        limit=500,
    )


# ── Export/Import Routes ─────────────────────────────────────

@router.get("/export")
async def export_session(request: Request, session_id: str) -> dict[str, Any]:
    """Export a complete session as self-contained JSON."""
    deps = request.app.state.deps
    if not deps.recorder:
        raise HTTPException(status_code=503, detail="Recorder not available")

    return await deps.recorder.export_session(session_id)


# ── Approval Routes ──────────────────────────────────────────

@router.post("/approval/{task_id}")
async def resolve_approval(
    request: Request, session_id: str, task_id: str, body: ApprovalRequest,
) -> dict[str, str]:
    """Resolve a pending approval."""
    deps = request.app.state.deps

    await deps.event_bus.emit({
        "session_id": session_id,
        "agent_id": None,
        "event_type": "approval_resolved",
        "payload": {
            "task_id": task_id,
            "decision": body.decision,
            "modified_action": body.modified_action,
            "resolved_by": "human",
        },
    })

    # Resume the session if it was paused for approval
    session = deps.state_manager.get_session(session_id)
    if session and session.status == "paused":
        deps.state_manager.update_session_status(session_id, "running")
        if deps.redis:
            await deps.redis.set_pause_flag(session_id, False)
        deps.pause.set_local_flag(session_id, False)
        deps.pause.signal_resume(session_id)

    return {"status": "ok", "decision": body.decision}


# ── Injection Routes ─────────────────────────────────────────

@router.post("/inject")
async def inject_instruction(
    request: Request, session_id: str, body: InjectRequest,
) -> dict[str, str]:
    """Inject an instruction to a target agent (legacy path)."""
    deps = request.app.state.deps

    instruction = await deps.hitl.inject_instruction(
        session_id=session_id,
        agent_id=body.agent_id,
        message=body.message,
    )

    await deps.event_bus.emit({
        "session_id": session_id,
        "agent_id": body.agent_id,
        "event_type": "instruction_injected",
        "payload": {
            "instruction_id": instruction["id"],
            "agent_id": body.agent_id,
            "message": body.message,
            "injected_by": "human",
        },
    })

    return {"status": "ok", "agent_id": body.agent_id}


# ── Manual Task Assignment ───────────────────────────────────


class CreateTaskRequest(BaseModel):
    title: str
    description: str | None = None
    assigned_to: str | None = None
    priority: str = Field(default="medium", pattern=r"^(low|medium|high|critical)$")


@router.post("/tasks")
async def create_task(
    request: Request, session_id: str, body: CreateTaskRequest,
) -> dict[str, Any]:
    """Manually create a task (assigned by human).

    Emits task_created with source='human' so it's indistinguishable
    from agent-created tasks except via the source field.
    """
    import uuid as _uuid

    deps = request.app.state.deps
    session = deps.state_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    task_id = str(_uuid.uuid4())[:8]

    await deps.event_bus.emit({
        "session_id": session_id,
        "agent_id": body.assigned_to,
        "event_type": "task_created",
        "payload": {
            "task_id": task_id,
            "title": body.title,
            "description": body.description,
            "assigned_to": body.assigned_to,
            "priority": body.priority,
            "source": "human",
        },
        "metadata": {"source": "human"},
    })

    return {
        "task_id": task_id,
        "title": body.title,
        "assigned_to": body.assigned_to,
        "source": "human",
    }
