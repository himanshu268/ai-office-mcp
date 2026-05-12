"""E2E: Generic adapter — manual emit → timeline query → export → import roundtrip."""

from __future__ import annotations

from typing import Any

import pytest


@pytest.mark.asyncio
async def test_generic_full_flow(app_client: Any) -> None:
    client, _ = app_client

    # 1. Create session
    resp = await client.post(
        "/api/v1/sessions",
        json={"name": "Generic Test", "framework": "custom"},
    )
    assert resp.status_code == 201
    session_id = resp.json()["id"]

    # 2. Emit lifecycle events
    events = [
        ("agent_online", "a1", {"agent_id": "a1", "name": "Researcher"}),
        ("task_created", None, {"task_id": "t1", "title": "Research", "assigned_to": "a1"}),
        ("task_started", "a1", {"task_id": "t1", "agent_id": "a1"}),
        ("agent_busy", "a1", {"agent_id": "a1", "task_id": "t1"}),
        ("tool_called", "a1", {"agent_id": "a1", "tool_name": "search", "tool_input": {"q": "x"}, "invocation_id": "i1"}),
        ("tool_completed", "a1", {"agent_id": "a1", "tool_name": "search", "output": "ok"}),
        ("task_completed", "a1", {"task_id": "t1", "agent_id": "a1", "result": "done"}),
        ("agent_idle", "a1", {"agent_id": "a1"}),
    ]
    for et, aid, payload in events:
        r = await client.post(
            f"/api/v1/sessions/{session_id}/events",
            json={"event_type": et, "agent_id": aid, "payload": payload, "metadata": {}},
        )
        assert r.status_code == 201, r.text

    # Allow event bus to drain to recorder
    import asyncio
    await asyncio.sleep(0.2)

    # 3. Query timeline (recorder is wired to FakePostgres)
    r = await client.get(f"/api/v1/sessions/{session_id}/timeline")
    assert r.status_code == 200
    timeline = r.json()
    # session_started + 8 emitted = 9 events
    assert len(timeline) >= 9

    # 4. Export
    r = await client.get(f"/api/v1/sessions/{session_id}/export")
    assert r.status_code == 200
    exported = r.json()
    assert exported["version"] == "1.0"
    assert exported["metadata"]["event_count"] == len(timeline)

    # 5. Import roundtrip — must produce a new session id
    r = await client.post("/api/v1/sessions/import", json=exported)
    assert r.status_code == 200
    new_id = r.json()["session_id"]
    assert new_id != session_id

    await asyncio.sleep(0.1)

    # 6. Replay determinism — same event types in same order
    r = await client.get(f"/api/v1/sessions/{new_id}/timeline")
    assert r.status_code == 200
    new_timeline = r.json()
    orig_types = [e["event_type"] for e in timeline]
    new_types = [e["event_type"] for e in new_timeline]
    assert orig_types == new_types
