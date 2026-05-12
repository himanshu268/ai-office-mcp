"""Pydantic request/response models for the API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ── Request Models ────────────────────────────────────────────

class CreateSessionRequest(BaseModel):
    """Request body for creating a session."""
    name: str
    framework: str = Field(pattern=r"^(crewai|langgraph|autogen|custom)$")
    metadata: dict[str, Any] = Field(default_factory=dict)


class RegisterAgentRequest(BaseModel):
    """Request body for registering an agent."""
    agent_id: str
    name: str
    role: str | None = None
    department: str | None = None
    avatar: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class EmitEventRequest(BaseModel):
    """Request body for emitting an event."""
    event_type: str
    agent_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


# ── Response Models ───────────────────────────────────────────

class SessionResponse(BaseModel):
    """Response for a session."""
    id: str
    name: str
    framework: str
    status: str
    started_at: datetime
    ended_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentResponse(BaseModel):
    """Response for an agent."""
    session_id: str
    agent_id: str
    name: str
    role: str | None = None
    department: str | None = None
    avatar: str | None = None
    status: str = "online"
    current_task_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    registered_at: datetime | None = None


class EventResponse(BaseModel):
    """Response for an event."""
    event_id: str
    session_id: str
    agent_id: str | None = None
    event_type: str
    sequence_number: int
    timestamp: datetime
    payload: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)


class EventListResponse(BaseModel):
    """Paginated event list response."""
    events: list[EventResponse]
    total: int
    has_more: bool


class HealthResponse(BaseModel):
    """Health check response."""
    status: str = "ok"
    version: str = "0.1.0"
    services: dict[str, str] = Field(default_factory=dict)
