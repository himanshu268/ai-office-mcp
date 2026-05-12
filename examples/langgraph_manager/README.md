# LangGraph manager-orchestrated workflow

A 5-node LangGraph state machine that mirrors a real research team:

```
USER → MANAGER ─► RESEARCHER ─► MANAGER ─► WRITER ─► MANAGER → USER
        │   ▲          │            │   ▲      │
        │   └──────────┘            │   └──────┘
        │   (researcher escalates)  │   (writer escalates)
        │
        └─► HUMAN if manager itself can't answer
```

The manager scopes the topic, dispatches research, reviews findings, hands the brief to the writer, reviews the draft, and returns it to the user. If a sub-agent can't proceed, it escalates to the manager. If the manager can't answer either, an `approval_requested` event fires — surface it in the office UI's Approval Modal, or answer in the terminal.

Every node maps to a labeled office room in the AI Office UI. LLM calls render as `tool_called` / `tool_completed`. Edges render as `delegation_requested`.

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
python main.py "How do CRDTs handle concurrent edits in offline-first apps?"
```

The script prints a session URL like `http://localhost:3000/sessions/<id>` — open it to watch the graph traverse.

## CLI

```
python main.py [TOPIC] [options]

Positional:
  TOPIC                 Default: a CRDT question.

Optional:
  --api URL             Backend URL (default http://localhost:8000)
  --provider {deepseek,gemini,openai,anthropic}    auto-detected from env
  --model NAME          Override model
```

## How the office_mcp library is wired

```python
# 1.  Bridge — owns a local EventBus that forwards events to the running
#     backend over REST. Adapters and manual `emit()` calls both flow through it.
from office_bridge import OfficeBridge

async with OfficeBridge(
    api="http://localhost:8000",
    name="LangGraph manager run",
    framework="langgraph",
) as bridge:
    # 2.  Bring agents online — one labeled room each
    await bridge.emit("agent_online", "manager", {...})
    await bridge.emit("agent_online", "researcher", {...})
    await bridge.emit("agent_online", "writer", {...})

    # 3.  Compile the graph + run
    graph = build_graph(bridge, llm)
    result = await graph.ainvoke({"topic": "..."})
```

Inside each node, the same `bridge.emit()` writes the rich event stream:

```python
await bridge.emit("task_started", "researcher", {...})
await bridge.emit("agent_busy", "researcher", {...})
# … LLM call wrapped with tool_called / tool_completed …
await bridge.emit("message_sent", "researcher", {
    "from_agent": "researcher",
    "to_agent": "manager",
    "content": "Findings ready: 4 facts.",
})
await bridge.emit("task_completed", "researcher", {...})
await bridge.emit("agent_idle", "researcher", {...})
```

If the researcher gets stuck:

```python
await bridge.emit("approval_requested", "manager", {
    "approval_id": "...",
    "agent_id": "manager",
    "action": f"researcher blocked. Question: {question}",
    "context": {"from": "researcher", "question": question},
})
# … wait for human / UI approval …
await bridge.emit("approval_resolved", "manager", {
    "decision": "modified",
    "modified_action": human_answer,
    "resolved_by": "human",
})
```

That's the whole integration. No middleware, no decorators — explicit `emit()` calls at the boundaries you care about.

## File map

| File | What |
|---|---|
| `main.py` | The full LangGraph state machine + nodes |
| `requirements.txt` | LangGraph + LangChain providers + office-mcp |
| `../_shared/office_bridge.py` | EventBus → REST backend forwarder |
| `../_shared/llm.py` | DeepSeek / Gemini / OpenAI / Anthropic chat-model factory |

## Customizing

- **Add a new role**: define it in `ROLES`, add its node fn in `make_nodes`, wire edges in `build_graph`. Each role auto-renders as a new labeled room in the office.
- **Add a tool call**: emit `tool_called` before, `tool_completed` after. The agent walks to the Tool Station in the UI for the duration.
- **More HITL gates**: copy the `ask_human()` helper anywhere you want a pause + human input.
