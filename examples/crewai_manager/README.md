# CrewAI manager-orchestrated workflow

Three crew members under a hierarchical manager, with a real `escalate_to_human` tool that surfaces in the office UI as an `approval_requested` event.

```
                  ┌───────────┐
                  │   USER    │
                  └─────┬─────┘
                        ▼
                  ┌───────────┐
                  │  MANAGER  │ ◄── escalate_to_human() tool
                  └─┬─────────┘
                    │ delegates (CrewAI built-in)
            ┌───────┴────────┐
            ▼                ▼
      ┌───────────┐    ┌───────────┐
      │ RESEARCH  │    │  WRITER   │
      └───────────┘    └───────────┘
```

The CrewAI **`Process.hierarchical`** mode lets the manager delegate freely. Every `Delegate work to coworker` call surfaces in the office as a `delegation_requested` event. Each `ToolUsageStarted` becomes a `tool_called`. Task lifecycle (`task_started` / `task_completed`) maps to agents going busy / idle.

## Run

```bash
# 1. Make sure backend + frontend are running (see GETTING_STARTED.md)

# 2. Use the shared .venv at the repo root
source ../../.venv/bin/activate

# 3. Pick a provider — DeepSeek default
export DEEPSEEK_API_KEY=sk-...
#   or:  export GOOGLE_API_KEY=...      (Gemini 2.0 Flash)
#   or:  export OPENAI_API_KEY=sk-...
#   or:  export ANTHROPIC_API_KEY=sk-ant-...

# 4. Go
python main.py "What is the difference between WAL and rollback journals?"
```

Open the printed `http://localhost:3000/sessions/<id>` URL.

## How office_mcp wires in

```python
from office_mcp.adapters.crewai import CrewAIAdapter
from office_bridge import OfficeBridge

async with OfficeBridge(api="http://localhost:8000",
                         framework="crewai") as bridge:
    crew = build_crew(...)
    adapter = CrewAIAdapter(bridge.bus, session_id=bridge.session_id)
    await adapter.attach(crew)

    result = await asyncio.to_thread(crew.kickoff, inputs={"topic": ...})

    await adapter.detach()
```

The adapter listens to `crewai.events`:
- `CrewKickoffStartedEvent` → `session_started` + one `agent_online` per crew member
- `TaskStartedEvent` → `task_started` + `agent_busy`
- `TaskCompletedEvent` → `task_completed` + `agent_idle`
- `ToolUsageStartedEvent` → `tool_called` (or `delegation_requested` for `Delegate work to coworker`)
- `ToolUsageFinishedEvent` → `tool_completed`
- `AgentExecutionErrorEvent` → `task_failed`

Manual events (`agent_online` calls before `kickoff`, `approval_requested` from the escalation tool) flow through the same bus.

## Escalation tool

```python
@tool("escalate_to_human")
def escalate_to_human(question: str) -> str:
    """Ask the human operator a question the crew cannot answer."""
    # Emits approval_requested → blocks → emits approval_resolved
    ...
```

The manager agent has this tool wired. When the crew is truly stuck, the manager calls it; the office UI's Approval Modal pops up; the operator types an answer and clicks "Modify & Approve". The answer flows back to the manager's reasoning loop.

## CLI

```
python main.py [TOPIC] [options]

Optional:
  --api URL                                          backend URL (default :8000)
  --provider {deepseek,gemini,openai,anthropic}      auto-detected from env
  --model NAME                                       override model
```

## File map

| File | What |
|---|---|
| `main.py` | Crew + tasks + manager + escalation tool |
| `requirements.txt` | CrewAI + provider SDKs + office-mcp |
| `../_shared/office_bridge.py` | EventBus → REST forwarder |
| `../_shared/llm.py` | Provider factory |
