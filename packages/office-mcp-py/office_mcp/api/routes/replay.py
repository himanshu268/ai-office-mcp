"""Replay routes — seek, range, failure context, agent focus, import."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

router = APIRouter(prefix="/api/v1", tags=["replay"])


def _require_replay(request: Request) -> Any:
    deps = request.app.state.deps
    if not deps.replay:
        raise HTTPException(status_code=503, detail="Replay engine not available")
    return deps.replay


# ── Seek / Range / State ─────────────────────────────────────


@router.get("/sessions/{session_id}/seek")
async def seek(
    request: Request, session_id: str, timestamp: str,
) -> list[dict[str, Any]]:
    """Seek to a timestamp — returns 10 events before + 10 after."""
    return await _require_replay(request).seek(session_id, timestamp)


@router.get("/sessions/{session_id}/range")
async def get_range(
    request: Request, session_id: str, start_seq: int, end_seq: int,
) -> list[dict[str, Any]]:
    """Get events within a sequence number range."""
    return await _require_replay(request).get_range(
        session_id, start_seq, end_seq,
    )


@router.get("/sessions/{session_id}/state")
async def get_state(
    request: Request, session_id: str, timestamp: str,
) -> dict[str, dict[str, Any]]:
    """Reconstruct agent states at a given timestamp."""
    return await _require_replay(request).reconstruct_state_at(
        session_id, timestamp,
    )


# ── Failure context ──────────────────────────────────────────


@router.get("/sessions/{session_id}/failures/{event_id}/context")
async def failure_context(
    request: Request, session_id: str, event_id: int, count: int = 10,
) -> dict[str, Any]:
    """Get a failure event with surrounding context events."""
    return await _require_replay(request).get_failure_context(
        session_id, event_id, count,
    )


# ── Agent focus ──────────────────────────────────────────────


@router.get("/sessions/{session_id}/agents/{agent_id}/timeline")
async def agent_timeline(
    request: Request, session_id: str, agent_id: str,
) -> list[dict[str, Any]]:
    """Get full timeline for a single agent (focus mode)."""
    return await _require_replay(request).get_agent_timeline(
        session_id, agent_id,
    )


# ── Import ───────────────────────────────────────────────────


class ImportBody(BaseModel):
    version: str
    session: dict[str, Any] = {}
    agents: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    metadata: dict[str, Any] = {}


@router.post("/sessions/import")
async def import_session(
    request: Request, body: ImportBody,
) -> dict[str, str]:
    """Import a previously-exported session JSON. Returns new session_id."""
    new_id = await _require_replay(request).import_session(body.model_dump())
    return {"session_id": new_id}
