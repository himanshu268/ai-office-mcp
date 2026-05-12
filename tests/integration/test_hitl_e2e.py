"""E2E: HITL flow — pause → approval → resolve → resume → manual task."""

from __future__ import annotations

from typing import Any

import pytest


@pytest.mark.asyncio
async def test_hitl_full_flow(app_client: Any) -> None:
    client, _ = app_client

    # Create session
    r = await client.post(
        "/api/v1/sessions",
        json={"name": "HITL", "framework": "custom"},
    )
    session_id = r.json()["id"]

    # Bring an agent online
    await client.post(
        f"/api/v1/sessions/{session_id}/events",
        json={
            "event_type": "agent_online",
            "agent_id": "a1",
            "payload": {"agent_id": "a1", "name": "Researcher"},
            "metadata": {},
        },
    )

    # Pause
    r = await client.post(
        f"/api/v1/sessions/{session_id}/control", json={"action": "pause"},
    )
    assert r.status_code == 200
    assert r.json()["action"] == "pause"

    # Approval request
    r = await client.post(
        "/api/v1/hitl/approvals",
        json={
            "session_id": session_id,
            "agent_id": "a1",
            "action": "Send PII to vendor",
            "context": {"records": 42},
        },
    )
    assert r.status_code == 200
    approval_id = r.json()["id"]

    # List pending approvals
    r = await client.get(f"/api/v1/hitl/approvals?session_id={session_id}")
    assert r.status_code == 200
    pending = r.json()
    assert any(a["id"] == approval_id for a in pending)

    # Resolve approval
    r = await client.post(
        f"/api/v1/hitl/approvals/{approval_id}/resolve",
        json={"decision": "approved", "resolved_by": "human"},
    )
    assert r.status_code == 200
    assert r.json()["decision"] == "approved"

    # Inject instruction (emits instruction_injected)
    r = await client.post(
        "/api/v1/hitl/inject",
        json={
            "session_id": session_id,
            "agent_id": "a1",
            "message": "Focus on edge cases",
        },
    )
    assert r.status_code == 200

    # Manual task creation
    r = await client.post(
        f"/api/v1/sessions/{session_id}/tasks",
        json={"title": "Review draft", "assigned_to": "a1", "priority": "high"},
    )
    assert r.status_code == 200
    assert r.json()["source"] == "human"

    # Allow async event-bus drain
    import asyncio
    await asyncio.sleep(0.2)

    # Timeline must reflect: pause, approval_requested, approval_resolved,
    # session_resumed, instruction_injected, task_created (manual).
    r = await client.get(f"/api/v1/sessions/{session_id}/timeline")
    types = [e["event_type"] for e in r.json()]
    assert "session_paused" in types
    assert "approval_requested" in types
    assert "approval_resolved" in types
    assert "session_resumed" in types
    assert "instruction_injected" in types
    assert types.count("task_created") >= 1
