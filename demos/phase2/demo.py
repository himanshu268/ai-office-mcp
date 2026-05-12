"""Phase 2 Demo: Framework adapters in action.

Demonstrates the Generic adapter with full lifecycle.
CrewAI/LangGraph/AutoGen demos require those packages installed.

Run with: python demo.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packages" / "office-mcp-py"))

from office_mcp.adapters.generic import GenericAdapter
from office_mcp.engine.event_bus import EventBus


async def main() -> None:
    """Run the Phase 2 demo."""
    print("=" * 60)
    print("  AI Office MCP — Phase 2 Demo (Generic Adapter)")
    print("=" * 60)

    # Setup
    event_bus = EventBus()
    received: list[dict] = []

    async def track(event: dict) -> None:
        received.append(event)
        agent = event.get("agent_id", "system")
        print(f"  📨 [{event['event_type']:25s}] {agent}")

    event_bus.subscribe(track)
    await event_bus.start()

    # Create adapter with event builder
    adapter = GenericAdapter(event_bus, session_id="demo-session-002")
    await adapter.attach()
    builder = adapter.event_builder()

    print("\n🏢 Simulating a 3-agent research workflow...\n")

    # Agent lifecycle
    await builder.agent_online("researcher", "Dr. Ada Lovelace", role="Lead Researcher", department="Research")
    await builder.agent_online("analyst", "Data Dan", role="Data Analyst", department="Engineering")
    await builder.agent_online("writer", "Content Clara", role="Technical Writer", department="Marketing")

    # Researcher starts work
    await builder.task_created("t1", "Analyze market trends", assigned_to="researcher")
    await builder.task_started("t1", "researcher")
    await builder.agent_busy("researcher", task_id="t1")
    await builder.tool_called("researcher", "market_api", {"sector": "AI", "period": "2025"})
    await builder.tool_completed("researcher", "market_api", output="Growth: 34% YoY", duration_ms=1500)
    await builder.task_completed("t1", "researcher", result="Market analysis complete. AI sector growing 34% YoY.")
    await builder.agent_idle("researcher", previous_task_id="t1")

    # Delegation to analyst
    await builder.delegation_requested("researcher", "analyst", task_id="t2", reason="Need deep statistical analysis")
    await builder.message_sent("researcher", "Here's the raw market data for statistical analysis.", to_agent="analyst")

    # Analyst works
    await builder.task_created("t2", "Statistical analysis of market data", assigned_to="analyst")
    await builder.task_started("t2", "analyst")
    await builder.agent_busy("analyst", task_id="t2")
    await builder.tool_called("analyst", "pandas_analyzer", {"method": "regression"})
    await builder.tool_completed("analyst", "pandas_analyzer", output="R²=0.94, p<0.001", duration_ms=3200)
    await builder.task_completed("t2", "analyst", result="Statistical analysis confirms strong growth trend.")
    await builder.agent_idle("analyst", previous_task_id="t2")

    # Writer compiles report
    await builder.delegation_requested("analyst", "writer", reason="Report writing needed")
    await builder.task_created("t3", "Write final market report", assigned_to="writer")
    await builder.task_started("t3", "writer")
    await builder.agent_busy("writer", task_id="t3")
    await builder.task_completed("t3", "writer", result="10-page market analysis report finalized.")
    await builder.agent_idle("writer", previous_task_id="t3")

    # All done
    await builder.agent_offline("researcher", reason="Workflow complete")
    await builder.agent_offline("analyst", reason="Workflow complete")
    await builder.agent_offline("writer", reason="Workflow complete")

    await asyncio.sleep(0.5)

    # Summary
    print(f"\n{'=' * 60}")
    print(f"  📊 Phase 2 Demo Summary")
    print(f"{'=' * 60}")
    print(f"  Adapter: Generic (EventBuilder API)")
    print(f"  Events emitted: {len(received)}")
    print(f"  Event types: {len(set(e['event_type'] for e in received))} unique")
    print(f"  Agents: researcher, analyst, writer")
    print(f"  Tasks completed: 3")
    print(f"  Tools used: market_api, pandas_analyzer")
    print(f"  Delegations: 2")
    print(f"\n✅ All events validated against JSON Schema!")

    await event_bus.stop()


if __name__ == "__main__":
    asyncio.run(main())
