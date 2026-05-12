# Generic Adapter Quickstart

Use the generic adapter when no framework adapter exists, or when you control the agent runtime yourself.

## Prerequisites

- Python 3.12+
- A running AI Office MCP backend (`make dev`)

## Install

```bash
pip install office-mcp
```

## Emit events

Two styles — fluent builder, or raw `emit()`.

### Builder

```python
from office_mcp.adapters.generic import GenericAdapter
from office_mcp.engine.event_bus import EventBus

bus = EventBus()
await bus.start()

adapter = GenericAdapter(bus, session_id="custom-run")
await adapter.attach()
b = adapter.event_builder()

await b.agent_online("a1", "Researcher", role="Lead Researcher")
await b.task_created("t1", "Survey papers", assigned_to="a1")
await b.task_started("t1", "a1")
await b.tool_called("a1", "arxiv_search", {"query": "AI safety"})
await b.tool_completed("a1", "arxiv_search", output="15 papers")
await b.task_completed("t1", "a1", result="done")
await b.agent_idle("a1")
```

### Raw

```python
await adapter.emit({
    "event_type": "task_failed",
    "agent_id": "a1",
    "payload": {"task_id": "t1", "agent_id": "a1", "error": "boom"},
})
```

The raw form validates the payload against the JSON Schema before emitting. Invalid payloads raise `ValueError`.

## HITL: read injected instructions

```python
adapter.set_hitl(deps.hitl)  # wire the HITLEngine
instr = await adapter.poll_instructions("a1")
if instr is not None:
    print("Human said:", instr["message"])
```

## HITL: pause checkpoint

`adapter.emit()` checks the cooperative pause flag before publishing. To add explicit checkpoints elsewhere in your loop:

```python
await adapter.check_pause("a1")  # blocks if paused
```

## Notes

- The generic adapter does not infer department/role — pass them explicitly to `agent_online`.
- All event types live in `office_mcp.engine.validator.EVENT_TYPE_SCHEMA_MAP`. Schemas are in `packages/office-mcp-shared/schemas/`.
