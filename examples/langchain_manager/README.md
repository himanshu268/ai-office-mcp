# LangChain manager-orchestrated workflow

Idiomatic LangChain pattern: **one agent (the manager) loops with tools, and the tools are the other agents.** Each tool wraps a sub-agent's chain. The manager also has an `escalate_to_human` tool for HITL.

```
              ┌───────────┐
              │   USER    │
              └─────┬─────┘
                    ▼
              ┌────────────────┐
              │   MANAGER      │  (LangChain AgentExecutor)
              └─┬─┬─┬──────────┘
                │ │ │
                │ │ └─► escalate_to_human(q)  ─► HITL approval modal
                │ └────► hire_writer(brief)    ─► Writer chain
                └──────► hire_researcher(q)    ─► Researcher chain
```

Why this pattern: LangChain's `create_tool_calling_agent` already handles the manager's reasoning loop. By exposing the sub-agents as **tools**, the manager naturally decides when to delegate, in what order, and whether to escalate.

## Run

```bash
cd examples/langchain_manager
# Use the shared .venv at the repo root
source ../../.venv/bin/activate

export DEEPSEEK_API_KEY=sk-...
#   or:  export GOOGLE_API_KEY=...      (Gemini 2.0 Flash)
#   or:  export OPENAI_API_KEY=sk-...
#   or:  export ANTHROPIC_API_KEY=sk-ant-...

python main.py "Why does Postgres MVCC need vacuum?"
```

## How office_mcp wires in

LangChain doesn't have a built-in office_mcp adapter (yet — see roadmap), so this example uses the **manual emit** pattern: each tool wraps its work with `bridge.emit(...)` calls at the boundaries.

```python
from office_bridge import OfficeBridge

async with OfficeBridge(api="http://localhost:8000",
                         framework="langchain") as bridge:
    # Bring agents online → labeled rooms in the office UI
    await bridge.emit("agent_online", "manager", {...})
    await bridge.emit("agent_online", "researcher", {...})
    await bridge.emit("agent_online", "writer", {...})

    executor = build_manager(llm)
    result = await executor.ainvoke({"topic": "..."})
```

Each `@tool` does:

```python
@tool("hire_researcher")
def hire_researcher(question: str) -> str:
    async def _run_research():
        await bridge.emit("delegation_requested", "manager", {...})
        await bridge.emit("task_started", "researcher", {...})
        await bridge.emit("agent_busy", "researcher", {...})
        text = await _llm_call("researcher", system, question)
        await bridge.emit("message_sent", "researcher", {...})
        await bridge.emit("task_completed", "researcher", {...})
        await bridge.emit("agent_idle", "researcher", {...})
        return text
    return _run(_run_research())
```

The result: every step the manager takes — choosing a tool, calling it, getting the result back — renders as a real interaction in the office.

## CLI

```
python main.py [TOPIC] [options]

Optional:
  --api URL                                          backend URL (default :8000)
  --provider {deepseek,gemini,openai,anthropic}      auto-detected from env
  --model NAME                                       override
```

## File map

| File | What |
|---|---|
| `main.py` | Manager `AgentExecutor` + 3 tools (researcher, writer, escalate) |
| `requirements.txt` | LangChain + provider SDKs + office-mcp |
| `../_shared/office_bridge.py` | EventBus → REST forwarder |
| `../_shared/llm.py` | Provider factory |
