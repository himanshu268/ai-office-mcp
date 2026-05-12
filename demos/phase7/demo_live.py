"""Phase 7 live demo — drives the office UI through the running backend.

Open the frontend at http://localhost:3000/sessions/<printed_id> while this
script runs and watch agents walk to the Tool Station, send messages with
speech bubbles, delegate to each other, hit a HITL approval gate, and
finish their work.

Prereqs:
    1.  make dev               # Postgres + Redis + engine + gateway
    2.  cd packages/office-mcp-frontend && npm run dev
    3.  python demos/phase7/demo_live.py
"""

from __future__ import annotations

import asyncio
import random

import httpx

API = "http://localhost:8000"


async def post(c: httpx.AsyncClient, path: str, body: dict) -> dict:
    r = await c.post(f"{API}{path}", json=body, timeout=10.0)
    r.raise_for_status()
    return r.json() if r.content else {}


async def emit(c: httpx.AsyncClient, sid: str, etype: str, agent_id: str | None, payload: dict, metadata: dict | None = None) -> None:
    await post(
        c,
        f"/api/v1/sessions/{sid}/events",
        {
            "event_type": etype,
            "agent_id": agent_id,
            "payload": payload,
            "metadata": metadata or {},
        },
    )


async def beat(seconds: float = 0.8) -> None:
    """Pause between events so the UI animation can play out."""
    await asyncio.sleep(seconds)


async def scene_kickoff(c: httpx.AsyncClient, sid: str) -> None:
    """Bring the cast online."""
    cast = [
        ("ada",   "Dr. Ada",       "Lead Researcher", "Research"),
        ("dan",   "Data Dan",      "Data Analyst",    "Engineering"),
        ("clara", "Content Clara", "Tech Writer",     "Marketing"),
        ("quinn", "QA Quinn",      "Quality Lead",    "Management"),
    ]
    for aid, name, role, dept in cast:
        await emit(c, sid, "agent_online", aid, {
            "agent_id": aid, "name": name, "role": role, "department": dept,
        })
        await beat(0.4)


async def scene_research(c: httpx.AsyncClient, sid: str) -> None:
    """Ada researches papers — walks to the Tool Station, then back."""
    await emit(c, sid, "task_created", None, {
        "task_id": "t1", "title": "Survey AI safety papers", "assigned_to": "ada",
    })
    await beat()
    await emit(c, sid, "task_started", "ada", {"task_id": "t1", "agent_id": "ada"})
    await emit(c, sid, "agent_busy",   "ada", {"agent_id": "ada", "task_id": "t1"})
    await beat()

    # Tool call — Ada walks to Tool Station
    await emit(c, sid, "tool_called", "ada", {
        "agent_id": "ada", "tool_name": "arxiv_search",
        "tool_input": {"query": "AI safety 2026"},
        "invocation_id": "inv-1",
    })
    await beat(2.0)

    await emit(c, sid, "tool_completed", "ada", {
        "agent_id": "ada", "tool_name": "arxiv_search",
        "output": "Found 17 papers", "duration_ms": 1900,
    })
    await beat(1.5)

    # Ada speaks
    await emit(c, sid, "message_sent", "ada", {
        "from_agent": "ada",
        "content": "Got 17 candidates. Need stats from Dan.",
    })
    await beat(2.0)

    await emit(c, sid, "task_completed", "ada", {
        "task_id": "t1", "agent_id": "ada", "result": "17 papers indexed",
    })
    await emit(c, sid, "agent_idle", "ada", {"agent_id": "ada"})
    await beat()


async def scene_delegation(c: httpx.AsyncClient, sid: str) -> None:
    """Ada hands off to Dan — speech bubble + walk."""
    await emit(c, sid, "delegation_requested", "ada", {
        "from_agent": "ada", "to_agent": "dan",
        "reason": "Run regression on dataset",
    })
    await beat(2.0)

    await emit(c, sid, "task_created", None, {
        "task_id": "t2", "title": "Statistical analysis", "assigned_to": "dan",
    })
    await emit(c, sid, "task_started", "dan", {"task_id": "t2", "agent_id": "dan"})
    await emit(c, sid, "agent_busy",   "dan", {"agent_id": "dan", "task_id": "t2"})
    await beat()

    await emit(c, sid, "tool_called", "dan", {
        "agent_id": "dan", "tool_name": "pandas_regression",
        "tool_input": {"method": "ols"},
        "invocation_id": "inv-2",
    })
    await beat(2.0)

    await emit(c, sid, "tool_completed", "dan", {
        "agent_id": "dan", "tool_name": "pandas_regression",
        "output": "R²=0.94, p<0.001", "duration_ms": 2200,
    })

    await emit(c, sid, "message_sent", "dan", {
        "from_agent": "dan", "to_agent": "ada",
        "content": "Strong correlation. R² = 0.94.",
    })
    await beat(2.0)

    await emit(c, sid, "task_completed", "dan", {
        "task_id": "t2", "agent_id": "dan", "result": "Regression done",
    })
    await emit(c, sid, "agent_idle", "dan", {"agent_id": "dan"})
    await beat()


async def scene_approval(c: httpx.AsyncClient, sid: str) -> None:
    """Clara needs approval to publish. Demo auto-approves after a beat."""
    # Create approval (auto-pauses the session)
    r = await post(c, "/api/v1/hitl/approvals", {
        "session_id": sid, "agent_id": "clara",
        "action": "Publish report to public blog",
        "context": {"audience": "external", "estimated_reach": 25_000},
    })
    approval_id = r["id"]
    print(f"   🔐 Approval gate hit — id={approval_id} (auto-approving in 3s)")
    await beat(3.0)

    await post(c, f"/api/v1/hitl/approvals/{approval_id}/resolve", {
        "decision": "approved", "resolved_by": "human",
    })
    await beat(1.5)


async def scene_writeup(c: httpx.AsyncClient, sid: str) -> None:
    """Clara writes the report; Quinn reviews."""
    await emit(c, sid, "task_created", None, {
        "task_id": "t3", "title": "Draft executive summary", "assigned_to": "clara",
    })
    await emit(c, sid, "task_started", "clara", {"task_id": "t3", "agent_id": "clara"})
    await emit(c, sid, "agent_busy",   "clara", {"agent_id": "clara", "task_id": "t3"})
    await beat()

    await emit(c, sid, "message_sent", "clara", {
        "from_agent": "clara", "to_agent": "quinn",
        "content": "Draft ready — please review section 3.",
    })
    await beat(2.0)

    await emit(c, sid, "task_completed", "clara", {
        "task_id": "t3", "agent_id": "clara", "result": "Draft v1",
    })
    await emit(c, sid, "agent_idle", "clara", {"agent_id": "clara"})
    await beat()

    await emit(c, sid, "task_created", None, {
        "task_id": "t4", "title": "QA review", "assigned_to": "quinn",
    })
    await emit(c, sid, "task_started", "quinn", {"task_id": "t4", "agent_id": "quinn"})
    await emit(c, sid, "agent_busy",   "quinn", {"agent_id": "quinn", "task_id": "t4"})
    await beat(1.5)

    await emit(c, sid, "tool_called", "quinn", {
        "agent_id": "quinn", "tool_name": "lint_report",
        "tool_input": {"file": "report.md"},
        "invocation_id": "inv-3",
    })
    await beat(1.5)

    await emit(c, sid, "tool_completed", "quinn", {
        "agent_id": "quinn", "tool_name": "lint_report",
        "output": "1 broken link, 0 typos",
    })
    await beat()

    # Random failure to populate Failure Inspector
    if random.random() < 0.4:
        await emit(c, sid, "tool_failed", "quinn", {
            "agent_id": "quinn", "tool_name": "publish",
            "error": "S3 503 — retry exhausted",
            "error_type": "TransientError",
        })
        await beat()

    await emit(c, sid, "message_sent", "quinn", {
        "from_agent": "quinn", "to_agent": "clara",
        "content": "LGTM after fixing the broken link.",
    })
    await beat(2.0)

    await emit(c, sid, "task_completed", "quinn", {
        "task_id": "t4", "agent_id": "quinn", "result": "Approved",
    })
    await emit(c, sid, "agent_idle", "quinn", {"agent_id": "quinn"})


async def main() -> None:
    print("AI Office MCP — Phase 7 Live Demo")
    print("Make sure: `make dev` and `npm run dev` are running.\n")

    async with httpx.AsyncClient() as c:
        # Sanity check
        try:
            r = await c.get(f"{API}/health", timeout=3.0)
            r.raise_for_status()
        except Exception as e:
            print(f"✗ Backend at {API} is not reachable: {e}")
            print("  Run `make dev` first.")
            return

        # Create session
        sess = await post(c, "/api/v1/sessions", {
            "name": "Live Office Demo",
            "framework": "custom",
        })
        sid = sess["id"]
        print(f"✓ Session created: {sid}")
        print(f"  Open: http://localhost:3000/sessions/{sid}")
        print(f"  Or watch the replay later: http://localhost:3000/sessions/{sid}/replay\n")
        await asyncio.sleep(2.0)  # let the user click the link

        await scene_kickoff(c, sid)
        await scene_research(c, sid)
        await scene_delegation(c, sid)
        await scene_approval(c, sid)
        await scene_writeup(c, sid)

        print("\n✓ Demo complete. Replay available at:")
        print(f"  http://localhost:3000/sessions/{sid}/replay")


if __name__ == "__main__":
    asyncio.run(main())
