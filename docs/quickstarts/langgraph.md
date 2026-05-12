# LangGraph Quickstart

Visualize a LangGraph state machine as agents in a virtual office.

## Prerequisites

- Python 3.12+
- A running AI Office MCP backend (`make dev`)
- A compiled LangGraph `CompiledGraph`

## Install

```bash
pip install office-mcp[langgraph]
```

## Attach the adapter

```python
from langgraph.graph import StateGraph
from office_mcp.adapters.langgraph import LangGraphAdapter
from office_mcp.engine.event_bus import EventBus

# Build your graph as usual
builder = StateGraph(MyState)
builder.add_node("plan",   plan_node)
builder.add_node("search", search_node)
builder.add_node("write",  write_node)
builder.add_edge("plan", "search")
builder.add_edge("search", "write")
builder.set_entry_point("plan")
graph = builder.compile()

# Attach — returns an ObservedGraph proxy
bus = EventBus()
await bus.start()
adapter = LangGraphAdapter(bus, session_id="my-graph")
observed = await adapter.attach(graph)

# Use the proxy in place of the original graph
result = await observed.ainvoke({"input": "..."})

await adapter.detach()
await bus.stop()
```

## What gets emitted

| Graph event | MCP event |
|---|---|
| Node entered | `task_started` + `agent_busy` |
| Node exited | `task_completed` + `agent_idle` (with `state_diff` in metadata) |
| Edge traversed | `delegation_requested` (with `conditional` flag) |
| Exception | `task_failed` |

Each node becomes a virtual agent (`node-<name>`) so you can see the graph as a team collaborating.

## HITL pause

The adapter checks the cooperative pause flag before entering each node — pause the session and the next node will block until resumed.

## Notes

- Use `await observed.ainvoke(...)`. `observed.invoke(...)` works but cannot capture events when called from within an existing event loop.
- Conditional edge detection inspects `graph.builder._conditional_edges`. Custom builders may need extra wiring.
