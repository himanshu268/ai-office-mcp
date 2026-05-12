# LangGraph + LangChain Live Demo

Watch a real LangGraph state machine traverse 3 nodes (Planner → Researcher → Writer) — each calling OpenAI or Anthropic via LangChain — visualized as agents working in the AI Office UI.

## What you'll see

1. Three nodes come online as labeled office rooms (Planner / Researcher / Writer).
2. Planner node calls the LLM, returns a JSON 3-subtopic plan; speech bubble shows it.
3. Edge `planner → researcher` renders as `delegation_requested` — Planner walks toward Researcher.
4. Researcher node loops 3 times, querying the LLM per subtopic, messaging findings to Writer.
5. Writer node synthesizes into a final summary (printed in terminal + activity log).
6. Replay the entire LangGraph traversal at any speed afterward.

Every LLM call shows up as `tool_called` (with prompt preview) → `tool_completed` (with output + duration_ms).

## Prereqs

You need three things running on your machine:

1. **Postgres + Redis** (engine persistence)
2. **Engine** (FastAPI backend on `:8000`)
3. **Frontend** (Next.js on `:3000`)

### Option A — Native macOS (no Docker)

```bash
brew install postgresql@16 redis
brew services start postgresql@16
brew services start redis
createdb ai_office_mcp

cd packages/office-mcp-py
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e .
DATABASE_URL=postgresql://$USER@localhost:5432/ai_office_mcp \
REDIS_URL=redis://localhost:6379 \
uvicorn office_mcp.api.app:create_app --factory --reload --port 8000

# In another terminal:
cd packages/office-mcp-frontend && npm install && npm run dev
```

### Option B — Docker

```bash
make dev
cd packages/office-mcp-frontend && npm run dev
```

## Run the demo

```bash
cd demos/llm_live
pip install -r requirements.txt

# Provide ONE:
export OPENAI_API_KEY=sk-...
# OR
export ANTHROPIC_API_KEY=sk-ant-...

python demo.py "Compare Rust and Go for backend services."
```

The script prints a session URL — open it in your browser to watch the LangGraph nodes work.

### No API key handy?

```bash
python demo.py "your question" --dry-run
```

Canned responses. Same UI behavior, no provider call.

## CLI

```
python demo.py [QUESTION] [options]

Positional:
  QUESTION              Default: "Compare Rust and Go for backend services."

Optional:
  --provider {openai,anthropic}    auto-detected from env
  --model NAME                     override (gpt-4o-mini / claude-haiku-4-5-20251001)
  --api URL                        backend URL (default http://localhost:8000)
  --dry-run                        canned LLM responses; no API key required
```

## Graph shape

```
       ┌─────────┐    ┌────────────┐    ┌────────┐
START─►│ Planner │───►│ Researcher │───►│ Writer │───►END
       └─────────┘    └────────────┘    └────────┘
        Pixel Pat       Block Bob       Content Clara
        (Mgmt)          (Research)      (Marketing)
```

LangGraph state is `TypedDict { question, plan, findings, summary }`. Each node mutates the keys it owns; LangGraph merges the partial dicts into the running state.

## Costs

Default models: `gpt-4o-mini` / `claude-haiku-4-5-20251001`. One run ≈ 5 LLM calls totaling ~2-3K tokens — well under $0.01 either way.

## What's emitted

| LangGraph step | MCP events fired |
|---|---|
| Node added to graph | `agent_online` (per node) |
| Node entry | `task_created`, `task_started`, `agent_busy` |
| LLM call begins | `tool_called` (tool_name=`llm_chat`) |
| LLM call returns | `tool_completed` (output + duration_ms) |
| Node output → next node | `message_sent` |
| Edge traversal | `delegation_requested` |
| Node exit | `task_completed`, `agent_idle` |

Open `/sessions/<id>/replay` afterward to scrub through every step.

## Troubleshooting

- **`Backend not reachable at http://localhost:8000`** → engine isn't running. See "Prereqs".
- **`ModuleNotFoundError: langchain_openai`** → `pip install -r requirements.txt`.
- **Planner fails with "did not return valid JSON"** → small models occasionally return prose. Try `--model gpt-4o` or use `--dry-run` first to verify the pipeline.
- **Want to swap nodes for tools / swarm / tool-calling agents?** → see [docs/integrations.md](../../docs/integrations.md). The pattern stays the same: emit per node enter/exit + per LLM call.

## Pattern for your own LangGraph

Every node follows this shape:

```python
async def my_node(state: GraphState) -> dict:
    task_id = f"my-{uuid.uuid4().hex[:6]}"
    await office.emit("task_started", "my_node", {
        "task_id": task_id, "agent_id": "my_node", "title": "...",
    })
    await office.emit("agent_busy", "my_node", {"agent_id": "my_node", "task_id": task_id})

    output = await call_llm(...)   # tool_called/tool_completed wrapped here

    await office.emit("message_sent", "my_node", {
        "from_agent": "my_node", "content": output,
    })
    await office.emit("task_completed", "my_node", {
        "task_id": task_id, "agent_id": "my_node", "result": output[:120],
    })
    return {"my_output": output}
```

Copy `demo.py`, rename the nodes, swap the prompts, add edges. That's it.
