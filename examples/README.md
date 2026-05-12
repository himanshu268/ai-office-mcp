# Examples

Runnable, **out-of-tree** examples showing how to wire AI Office MCP into the most common Python agent frameworks. Each example is a self-contained project with its own `requirements.txt` — `cd` in, install, set an API key, run.

All three implement the **same workflow** so you can compare frameworks directly:

> User gives the manager a topic. Manager scopes it, dispatches research, reviews findings, hands a brief to the writer, reviews the draft, ships back to the user. If a sub-agent gets stuck, it escalates to the manager. If the manager itself can't answer, it escalates to a human via an `approval_requested` event that surfaces in the office UI.

## Shared venv (one-time)

All three examples share a single `.venv` at the repo root (`ai-office-mcp/.venv`). Install everything once:

```bash
cd /Volumes/new\ drive/office/ai-office-mcp
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e "packages/office-mcp-py[dev]"
pip install langgraph langchain-core langchain-openai langchain-google-genai langchain-anthropic crewai crewai-tools httpx
```

Activate it from any example:

```bash
source /Volumes/new\ drive/office/ai-office-mcp/.venv/bin/activate
```

## Choose your framework

| Example | Framework | Pattern | Read |
|---|---|---|---|
| [`langgraph_manager/`](langgraph_manager/) | **LangGraph** | Explicit state machine with conditional edges for HITL loops | [README](langgraph_manager/README.md) |
| [`crewai_manager/`](crewai_manager/) | **CrewAI** | `Process.hierarchical` — manager delegates with built-in CrewAI tools | [README](crewai_manager/README.md) |
| [`langchain_manager/`](langchain_manager/) | **LangChain** | `AgentExecutor` where sub-agents are exposed as tools | [README](langchain_manager/README.md) |

## Provider support (any of)

Examples auto-detect the provider from your environment. Pick one:

| Provider | Env var | Default model |
|---|---|---|
| **DeepSeek** *(recommended — fast + cheap)* | `DEEPSEEK_API_KEY` | `deepseek-chat` |
| **Gemini 2.0 Flash** | `GOOGLE_API_KEY` *(or `GEMINI_API_KEY`)* | `gemini-2.0-flash` |
| **OpenAI** | `OPENAI_API_KEY` | `gpt-4o-mini` |
| **Anthropic** | `ANTHROPIC_API_KEY` | `claude-haiku-4-5-20251001` |

Override the model with `--model NAME`. Override the provider with `--provider {deepseek,gemini,openai,anthropic}`.

## Prereqs (every example)

The AI Office backend + frontend must be running:

```bash
# 1. Persistence (native, no Docker)
brew install postgresql@16 redis
brew services start postgresql@16 redis
createdb ai_office_mcp

# 2. Engine
cd packages/office-mcp-py
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e .
DATABASE_URL=postgresql://$USER@localhost:5432/ai_office_mcp \
REDIS_URL=redis://localhost:6379 \
uvicorn office_mcp.api.app:create_app --factory --reload --port 8000

# 3. Frontend (in another terminal)
cd packages/office-mcp-frontend
npm install && npm run dev
```

Or with Docker: `make dev`.

## Pattern: how integration works

Every example uses the same `OfficeBridge` helper — a thin layer over `office_mcp.engine.event_bus.EventBus` that **forwards every emitted event to the running backend over REST**. That way framework adapters (LangGraphAdapter, CrewAIAdapter, AutoGenAdapter, GenericAdapter) can run out-of-process from the engine.

```python
# All examples start with:
from office_bridge import OfficeBridge

async with OfficeBridge(api="http://localhost:8000",
                         name="My run",
                         framework="langgraph") as bridge:
    # bridge.bus is a real office_mcp EventBus.
    # bridge.session_id is the backend session id.
    # bridge.emit(...) emits an event that auto-forwards to the backend.
    ...
```

You then either:

1. **Pass `bridge.bus` to a framework adapter**:
   ```python
   from office_mcp.adapters.crewai import CrewAIAdapter
   adapter = CrewAIAdapter(bridge.bus, session_id=bridge.session_id)
   await adapter.attach(crew)
   ```
2. **Or call `bridge.emit(event_type, agent_id, payload)` manually** at the boundaries you care about. Useful when the framework doesn't have a built-in adapter (LangChain) or when you want to add custom events on top of an adapter.

## Where to look next

- [`docs/integrations.md`](../docs/integrations.md) — full per-framework reference with copy-paste blocks for LangChain callbacks, OpenAI Assistants, raw loops.
- [`docs/architecture.md`](../docs/architecture.md) — how the engine, gateway, and frontend fit together.
- [`docs/quickstarts/`](../docs/quickstarts/) — minimum-viable adapter snippets, no manager pattern.
