# CrewAI Quickstart

Get an AI Office view of a CrewAI crew in 5 minutes.

## Prerequisites

- Python 3.12+
- A running AI Office MCP backend (`make dev`)
- A CrewAI crew (any version ≥ 0.30)

## Install

```bash
pip install office-mcp[crewai]
```

## Attach the adapter

```python
from crewai import Agent, Crew, Task
from office_mcp.adapters.crewai import CrewAIAdapter
from office_mcp.engine.event_bus import EventBus

# Build your crew as usual
researcher = Agent(role="Researcher", goal="...", backstory="...")
analyst = Agent(role="Analyst",   goal="...", backstory="...")
crew = Crew(agents=[researcher, analyst], tasks=[
    Task(description="Find recent papers", agent=researcher),
    Task(description="Summarize findings", agent=analyst),
])

# Attach the adapter — events stream to the engine
bus = EventBus()
await bus.start()
adapter = CrewAIAdapter(bus, session_id="my-session")
await adapter.attach(crew)

# Run as normal
result = crew.kickoff()

await adapter.detach()
await bus.stop()
```

## What gets emitted

| CrewAI event | MCP event |
|---|---|
| `CrewKickoffStartedEvent` | `session_started` + `agent_online` per crew member |
| `TaskStartedEvent` | `task_started` + `agent_busy` |
| `TaskCompletedEvent` | `task_completed` + `agent_idle` |
| `ToolUsageStartedEvent` | `tool_called` (or `delegation_requested`) |
| `ToolUsageFinishedEvent` | `tool_completed` |
| `AgentExecutionErrorEvent` | `task_failed` |

## Visualize

Open `http://localhost:3000/sessions/<session_id>` in the AI Office frontend to see the crew at work in the virtual office.

## HITL controls

The adapter checks the cooperative pause flag at safe boundaries (`TaskStartedEvent`, `ToolUsageStartedEvent`). Pausing a session blocks the next task/tool call until you resume.

## Notes

- CrewAI's listeners are global, so call `adapter.detach()` before reattaching.
- If `crewai` isn't installed at attach time, the adapter falls back to emitting `agent_online` for each crew member only — no runtime hooks.
