"""Phase 1 Demo: Register agents, emit events, query timeline.

Run with: python demo.py
Requires: PostgreSQL + Redis running (make dev-db)
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path

# Add the package to path for demo
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packages" / "office-mcp-py"))

from office_mcp.engine.event_bus import EventBus
from office_mcp.engine.registry import AgentRegistry
from office_mcp.engine.state_manager import StateManager


async def main() -> None:
    """Run the Phase 1 demo."""
    print("=" * 60)
    print("  AI Office MCP — Phase 1 Demo")
    print("=" * 60)

    # Initialize components
    event_bus = EventBus()
    registry = AgentRegistry()
    state_manager = StateManager()
    received_events: list[dict] = []

    # Subscribe to all events for tracking
    async def track_event(event: dict) -> None:
        received_events.append(event)
        print(f"  📨 [{event['event_type']}] agent={event.get('agent_id', 'N/A')} seq={event.get('sequence_number', '?')}")

    event_bus.subscribe(track_event)
    await event_bus.start()

    # 1. Create a session
    session_id = str(uuid.uuid4())
    session = state_manager.create_session(
        name="Research Report Generation",
        framework="custom",
        session_id=session_id,
    )
    print(f"\n✅ Session created: {session.name} ({session.id[:8]}...)")

    # 2. Register 3 agents
    agents_data = [
        {"agent_id": "researcher-01", "name": "Dr. Research", "role": "Senior Researcher", "department": "Research"},
        {"agent_id": "writer-01", "name": "Content Writer", "role": "Technical Writer", "department": "Engineering"},
        {"agent_id": "reviewer-01", "name": "QA Reviewer", "role": "Quality Reviewer", "department": "Management"},
    ]

    print("\n📋 Registering agents...")
    for agent in agents_data:
        await registry.register_agent(session_id=session_id, **agent)
        await event_bus.emit({
            "session_id": session_id,
            "agent_id": agent["agent_id"],
            "event_type": "agent_online",
            "payload": {"agent_id": agent["agent_id"], "name": agent["name"], "role": agent["role"], "department": agent["department"]},
        })

    print(f"  Registered {registry.agent_count(session_id)} agents")

    # 3. Emit task lifecycle events
    print("\n🔄 Running task simulation...")

    # Researcher: research task
    task1_id = str(uuid.uuid4())[:8]
    await event_bus.emit({"session_id": session_id, "agent_id": "researcher-01", "event_type": "task_created", "payload": {"task_id": task1_id, "title": "Research AI safety papers"}})
    await event_bus.emit({"session_id": session_id, "agent_id": "researcher-01", "event_type": "agent_busy", "payload": {"agent_id": "researcher-01", "task_id": task1_id}})
    await event_bus.emit({"session_id": session_id, "agent_id": "researcher-01", "event_type": "task_started", "payload": {"task_id": task1_id, "agent_id": "researcher-01"}})
    await event_bus.emit({"session_id": session_id, "agent_id": "researcher-01", "event_type": "tool_called", "payload": {"agent_id": "researcher-01", "tool_name": "arxiv_search", "tool_input": {"query": "AI safety"}}})
    await event_bus.emit({"session_id": session_id, "agent_id": "researcher-01", "event_type": "tool_completed", "payload": {"agent_id": "researcher-01", "tool_name": "arxiv_search", "output": "Found 15 papers", "duration_ms": 2300}})
    await event_bus.emit({"session_id": session_id, "agent_id": "researcher-01", "event_type": "task_completed", "payload": {"task_id": task1_id, "agent_id": "researcher-01", "result": "Research complete"}})
    await event_bus.emit({"session_id": session_id, "agent_id": "researcher-01", "event_type": "agent_idle", "payload": {"agent_id": "researcher-01", "previous_task_id": task1_id}})

    # Delegation: researcher → writer
    await event_bus.emit({"session_id": session_id, "agent_id": "researcher-01", "event_type": "delegation_requested", "payload": {"from_agent": "researcher-01", "to_agent": "writer-01", "reason": "Write report from research"}})
    await event_bus.emit({"session_id": session_id, "agent_id": "researcher-01", "event_type": "message_sent", "payload": {"from_agent": "researcher-01", "to_agent": "writer-01", "content": "Here are the research findings for the report."}})

    # Writer: write task
    task2_id = str(uuid.uuid4())[:8]
    await event_bus.emit({"session_id": session_id, "agent_id": "writer-01", "event_type": "task_created", "payload": {"task_id": task2_id, "title": "Write technical report"}})
    await event_bus.emit({"session_id": session_id, "agent_id": "writer-01", "event_type": "agent_busy", "payload": {"agent_id": "writer-01", "task_id": task2_id}})
    await event_bus.emit({"session_id": session_id, "agent_id": "writer-01", "event_type": "task_started", "payload": {"task_id": task2_id, "agent_id": "writer-01"}})
    await event_bus.emit({"session_id": session_id, "agent_id": "writer-01", "event_type": "task_completed", "payload": {"task_id": task2_id, "agent_id": "writer-01", "result": "Report drafted"}})

    # Reviewer: review task
    task3_id = str(uuid.uuid4())[:8]
    await event_bus.emit({"session_id": session_id, "agent_id": "reviewer-01", "event_type": "task_created", "payload": {"task_id": task3_id, "title": "Review report quality"}})
    await event_bus.emit({"session_id": session_id, "agent_id": "reviewer-01", "event_type": "task_started", "payload": {"task_id": task3_id, "agent_id": "reviewer-01"}})
    await event_bus.emit({"session_id": session_id, "agent_id": "reviewer-01", "event_type": "task_completed", "payload": {"task_id": task3_id, "agent_id": "reviewer-01", "result": "Approved with minor edits"}})

    # Send all agents offline
    for agent in agents_data:
        await event_bus.emit({"session_id": session_id, "agent_id": agent["agent_id"], "event_type": "agent_offline", "payload": {"agent_id": agent["agent_id"], "reason": "Session ending"}})

    # Allow queue to drain
    await asyncio.sleep(0.5)

    # 4. Summary
    print(f"\n{'=' * 60}")
    print(f"  📊 Summary")
    print(f"{'=' * 60}")
    print(f"  Session: {session.name}")
    print(f"  Agents: {registry.agent_count(session_id)}")
    print(f"  Events emitted: {len(received_events)}")
    print(f"  Event types: {sorted(set(e['event_type'] for e in received_events))}")

    # 5. Timeline replay
    print(f"\n  📼 Timeline Replay:")
    for i, event in enumerate(received_events):
        agent = event.get("agent_id", "system")
        print(f"    {i+1:2d}. [{event['event_type']:25s}] {agent}")

    await event_bus.stop()
    print(f"\n✅ Demo complete! {len(received_events)} events processed.")


if __name__ == "__main__":
    asyncio.run(main())
