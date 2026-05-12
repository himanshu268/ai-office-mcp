"""Agent routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from office_mcp.api.schemas import AgentResponse, RegisterAgentRequest

router = APIRouter(prefix="/api/v1/sessions/{session_id}/agents", tags=["agents"])


@router.get("", response_model=list[AgentResponse])
async def list_agents(request: Request, session_id: str) -> list[AgentResponse]:
    """List all agents in a session."""
    deps = request.app.state.deps
    agents = await deps.registry.list_agents(session_id)
    return [
        AgentResponse(
            session_id=a.session_id, agent_id=a.agent_id, name=a.name,
            role=a.role, department=a.department, avatar=a.avatar,
            status=a.status, current_task_id=a.current_task_id,
            metadata=a.metadata, registered_at=a.registered_at,
        )
        for a in agents
    ]


@router.post("", response_model=AgentResponse, status_code=201)
async def register_agent(
    request: Request, session_id: str, body: RegisterAgentRequest,
) -> AgentResponse:
    """Register an agent in a session."""
    deps = request.app.state.deps

    session = deps.state_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    record = await deps.registry.register_agent(
        session_id=session_id,
        agent_id=body.agent_id,
        name=body.name,
        role=body.role,
        department=body.department,
        avatar=body.avatar,
        metadata=body.metadata,
    )

    # Persist to PostgreSQL
    if deps.postgres:
        await deps.postgres.insert_agent(
            session_id, body.agent_id, body.name,
            body.role, body.department, body.avatar, body.metadata,
        )

    # Emit agent_online event
    await deps.event_bus.emit({
        "session_id": session_id,
        "agent_id": body.agent_id,
        "event_type": "agent_online",
        "payload": {
            "agent_id": body.agent_id,
            "name": body.name,
            "role": body.role,
            "department": body.department,
            "avatar": body.avatar,
        },
    })

    return AgentResponse(
        session_id=record.session_id, agent_id=record.agent_id,
        name=record.name, role=record.role, department=record.department,
        avatar=record.avatar, status=record.status,
        metadata=record.metadata, registered_at=record.registered_at,
    )


@router.get("/{agent_id}", response_model=AgentResponse)
async def get_agent(request: Request, session_id: str, agent_id: str) -> AgentResponse:
    """Get agent by ID."""
    deps = request.app.state.deps
    record = await deps.registry.get_agent(session_id, agent_id)
    if not record:
        raise HTTPException(status_code=404, detail="Agent not found")

    return AgentResponse(
        session_id=record.session_id, agent_id=record.agent_id,
        name=record.name, role=record.role, department=record.department,
        avatar=record.avatar, status=record.status,
        current_task_id=record.current_task_id,
        metadata=record.metadata, registered_at=record.registered_at,
    )
