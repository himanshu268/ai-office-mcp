"""Session routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from office_mcp.api.schemas import (
    CreateSessionRequest,
    EmitEventRequest,
    EventResponse,
    SessionResponse,
)

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


@router.get("", response_model=list[SessionResponse])
async def list_sessions(request: Request) -> list[SessionResponse]:
    """List all sessions."""
    deps = request.app.state.deps
    sessions = deps.state_manager.list_sessions()
    return [
        SessionResponse(
            id=s.id, name=s.name, framework=s.framework,
            status=s.status, started_at=s.started_at,
            ended_at=s.ended_at, metadata=s.metadata,
        )
        for s in sessions
    ]


@router.post("", response_model=SessionResponse, status_code=201)
async def create_session(request: Request, body: CreateSessionRequest) -> SessionResponse:
    """Create a new monitoring session."""
    deps = request.app.state.deps
    session = deps.state_manager.create_session(
        name=body.name, framework=body.framework, metadata=body.metadata,
    )

    # Persist to PostgreSQL
    if deps.postgres:
        await deps.postgres.insert_session(
            session.id, session.name, session.framework, session.metadata,
        )

    # Emit session_started event
    await deps.event_bus.emit({
        "session_id": session.id,
        "agent_id": None,
        "event_type": "session_started",
        "payload": {
            "session_id": session.id,
            "framework": session.framework,
            "name": session.name,
        },
    })

    return SessionResponse(
        id=session.id, name=session.name, framework=session.framework,
        status=session.status, started_at=session.started_at,
        metadata=session.metadata,
    )


@router.get("/{session_id}", response_model=SessionResponse)
async def get_session(request: Request, session_id: str) -> SessionResponse:
    """Get session by ID."""
    deps = request.app.state.deps
    session = deps.state_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    return SessionResponse(
        id=session.id, name=session.name, framework=session.framework,
        status=session.status, started_at=session.started_at,
        ended_at=session.ended_at, metadata=session.metadata,
    )


@router.get("/{session_id}/events", response_model=list[EventResponse])
async def get_session_events(
    request: Request,
    session_id: str,
    agent_id: str | None = None,
    event_type: str | None = None,
    limit: int = 100,
) -> list[EventResponse]:
    """Get events for a session."""
    deps = request.app.state.deps

    if not deps.recorder:
        raise HTTPException(status_code=503, detail="Timeline recorder not available")

    event_types = [event_type] if event_type else None
    events = await deps.recorder.get_timeline(
        session_id=session_id, agent_id=agent_id,
        event_types=event_types, limit=limit,
    )

    return [
        EventResponse(
            event_id=str(e.get("id", "")),
            session_id=str(e["session_id"]),
            agent_id=e.get("agent_id"),
            event_type=e["event_type"],
            sequence_number=e["sequence_number"],
            timestamp=e["timestamp"],
            payload=e["payload"] if isinstance(e["payload"], dict) else {},
            metadata=e.get("metadata", {}),
        )
        for e in events
    ]


@router.post("/{session_id}/events", response_model=EventResponse, status_code=201)
async def emit_event(
    request: Request, session_id: str, body: EmitEventRequest,
) -> EventResponse:
    """Emit an event into a session."""
    deps = request.app.state.deps

    session = deps.state_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    event = await deps.event_bus.emit({
        "session_id": session_id,
        "agent_id": body.agent_id,
        "event_type": body.event_type,
        "payload": body.payload,
        "metadata": body.metadata,
    })

    return EventResponse(
        event_id=event["event_id"],
        session_id=event["session_id"],
        agent_id=event.get("agent_id"),
        event_type=event["event_type"],
        sequence_number=event["sequence_number"],
        timestamp=event["timestamp"],
        payload=event["payload"],
        metadata=event.get("metadata", {}),
    )
