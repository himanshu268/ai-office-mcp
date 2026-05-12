# Integration Guide

How to wire AI Office MCP into the frameworks you already use. The platform is **observability-first**: you keep your agent code as-is, attach an adapter, and the office UI shows what's happening.

> **Mental model**: Your code emits *events* (a task started, a tool was called, agent A messaged agent B). Adapters translate framework-native callbacks into those events. The engine validates, persists, and broadcasts them. The frontend animates them as employees walking and talking in a virtual office.

---

## Prerequisites

```bash
# Backend stack (Postgres + Redis + engine + gateway)
cd ai-office-mcp
make dev

# Frontend
cd packages/office-mcp-frontend
npm install && npm run dev
# → http://localhost:3000
```

Engine is on `http://localhost:8000`, gateway on `ws://localhost:8080/ws`.

Install the Python SDK in your agent project:

```bash
pip install -e /path/to/ai-office-mcp/packages/office-mcp-py     # editable
# or with framework extras:
pip install -e '/path/to/ai-office-mcp/packages/office-mcp-py[crewai]'
```

For all examples below, you also need the engine running and a session created. The session API:

```python
import httpx

async def create_session(name: str, framework: str) -> str:
    async with httpx.AsyncClient() as c:
        r = await c.post(
            "http://localhost:8000/api/v1/sessions",
            json={"name": name, "framework": framework},
        )
        return r.json()["id"]
```

After your agent run, open `http://localhost:3000/sessions/<id>` to watch it live, or `/sessions/<id>/replay` to scrub the recording.

---

## 1. CrewAI

CrewAI fires events through its built-in `crewai_event_bus`. The `CrewAIAdapter` registers listeners on that bus.

```python
import asyncio
from crewai import Agent, Crew, Task
from office_mcp.adapters.crewai import CrewAIAdapter
from office_mcp.engine.event_bus import EventBus

async def main():
    session_id = await create_session("Research run", "crewai")

    bus = EventBus()
    await bus.start()

    # Wire the bus to publish into Redis so the gateway can fan-out to the UI.
    # If you only need recording, point persist_callback at PostgresStore.record.
    from office_mcp.persistence.redis_store import RedisStore
    redis = RedisStore("redis://localhost:6379")
    await redis.connect()
    bus.set_redis_callback(
        lambda e: redis.publish_event(e["session_id"], e),
    )

    adapter = CrewAIAdapter(bus, session_id=session_id)

    # ── Your normal CrewAI code ────────────────────────────────
    researcher = Agent(role="Researcher", goal="Find papers", backstory="…")
    writer     = Agent(role="Writer",     goal="Summarize",    backstory="…")
    crew = Crew(
        agents=[researcher, writer],
        tasks=[
            Task(description="Find 3 recent papers on RLHF", agent=researcher),
            Task(description="Write a 1-paragraph summary",   agent=writer),
        ],
    )

    await adapter.attach(crew)
    result = crew.kickoff()             # blocking — adapter listens during run
    await adapter.detach()
    await bus.stop()

asyncio.run(main())
```

What you'll see in the office:
- `agent_online` — both Researcher and Writer appear at desks
- `task_started` — the assigned agent walks to their desk and turns yellow (busy)
- `tool_called` — agent walks to "Tool Station", a 🔧 bubble appears
- `delegation_requested` — speech bubble "→ writer-01: ..." floats above the source
- `task_completed` — agent walks home and turns green (idle)

---

## 2. LangGraph

LangGraph is graph-based; each node becomes a virtual agent. The `LangGraphAdapter` returns an `ObservedGraph` proxy you use in place of the compiled graph.

```python
import asyncio
from typing import TypedDict
from langgraph.graph import StateGraph, END
from office_mcp.adapters.langgraph import LangGraphAdapter
from office_mcp.engine.event_bus import EventBus

class State(TypedDict):
    query: str
    docs: list[str]
    summary: str

def search(state: State) -> State:
    return {**state, "docs": ["paper-a", "paper-b"]}

def summarize(state: State) -> State:
    return {**state, "summary": "Found 2 papers."}

async def main():
    session_id = await create_session("Graph run", "langgraph")
    bus = EventBus(); await bus.start()

    builder = StateGraph(State)
    builder.add_node("search",    search)
    builder.add_node("summarize", summarize)
    builder.set_entry_point("search")
    builder.add_edge("search", "summarize")
    builder.add_edge("summarize", END)
    graph = builder.compile()

    adapter = LangGraphAdapter(bus, session_id=session_id)
    observed = await adapter.attach(graph)

    # IMPORTANT: invoke the proxy, not the original graph.
    final = await observed.ainvoke({"query": "RLHF", "docs": [], "summary": ""})

    await adapter.detach()
    await bus.stop()
```

Each node enter/exit emits `task_started` / `task_completed`. Edge traversal emits `delegation_requested` so node-to-node hand-offs show as employees walking to each other.

Conditional edges are detected automatically and tagged in metadata; you can filter for them in the timeline.

---

## 3. LangChain (raw chains, not LangGraph)

LangChain doesn't have a built-in event bus, so use the **GenericAdapter** with LangChain `Callbacks`. This pattern works for `langchain.agents`, `langchain.chains`, and any callback-supporting object.

```python
import asyncio, uuid
from langchain.callbacks.base import AsyncCallbackHandler
from langchain.agents import create_react_agent, AgentExecutor
from langchain_openai import ChatOpenAI
from office_mcp.adapters.generic import GenericAdapter
from office_mcp.engine.event_bus import EventBus

class OfficeMCPCallback(AsyncCallbackHandler):
    """Bridge LangChain callbacks → Office MCP events."""

    def __init__(self, adapter: GenericAdapter, agent_id: str, agent_name: str):
        self.adapter = adapter
        self.b = adapter.event_builder()
        self.agent_id = agent_id
        self.agent_name = agent_name

    async def on_chain_start(self, serialized, inputs, **kwargs):
        await self.b.agent_online(self.agent_id, self.agent_name, role="Reasoner")
        await self.b.task_started(
            task_id=kwargs.get("run_id", str(uuid.uuid4()))[:8],
            agent_id=self.agent_id,
            title=str(inputs)[:80],
        )
        await self.b.agent_busy(self.agent_id)

    async def on_chain_end(self, outputs, **kwargs):
        await self.b.task_completed(
            task_id=kwargs.get("run_id", "unknown")[:8],
            agent_id=self.agent_id,
            result=str(outputs)[:200],
        )
        await self.b.agent_idle(self.agent_id)

    async def on_tool_start(self, serialized, input_str, **kwargs):
        await self.b.tool_called(
            self.agent_id,
            tool_name=serialized.get("name", "tool"),
            tool_input={"input": input_str[:200]},
        )

    async def on_tool_end(self, output, **kwargs):
        await self.b.tool_completed(
            self.agent_id,
            tool_name=kwargs.get("name", "tool"),
            output=str(output)[:200],
        )

    async def on_llm_start(self, serialized, prompts, **kwargs):
        # Optional: emit message_sent so the office shows the LLM "thinking"
        await self.b.message_sent(
            from_agent=self.agent_id,
            content=prompts[0][:200] if prompts else "",
            to_agent="llm",
        )

async def main():
    session_id = await create_session("LangChain agent", "langchain")
    bus = EventBus(); await bus.start()
    adapter = GenericAdapter(bus, session_id=session_id)
    await adapter.attach()

    callback = OfficeMCPCallback(adapter, "react-1", "Reasoner")

    llm = ChatOpenAI(model="gpt-4")
    agent = create_react_agent(llm, tools=[...], prompt=...)
    executor = AgentExecutor(agent=agent, tools=[...], callbacks=[callback])

    await executor.ainvoke({"input": "What's the weather in Paris?"})

    await bus.stop()
```

The same pattern works for **LlamaIndex** (`CallbackManager` + `BaseCallbackHandler`) — write one bridge class and any chain that accepts callbacks gets observed.

---

## 4. AutoGen

AutoGen agents expose `register_reply` and `register_hook`. The `AutoGenAdapter` plugs into both.

```python
import asyncio
from autogen import ConversableAgent, GroupChat, GroupChatManager
from office_mcp.adapters.autogen import AutoGenAdapter
from office_mcp.engine.event_bus import EventBus

async def main():
    session_id = await create_session("Autogen chat", "autogen")
    bus = EventBus(); await bus.start()

    alice = ConversableAgent(
        name="Alice", system_message="You design APIs.",
        llm_config={"model": "gpt-4"},
    )
    bob = ConversableAgent(
        name="Bob", system_message="You review APIs.",
        llm_config={"model": "gpt-4"},
    )

    adapter = AutoGenAdapter(bus, session_id=session_id)
    await adapter.attach([alice, bob])

    # GroupChat speaker selection becomes delegation_requested events
    manager = GroupChatManager(
        groupchat=GroupChat(agents=[alice, bob], messages=[]),
    )
    await adapter.attach([manager])

    alice.initiate_chat(bob, message="Design an endpoint for /users")

    await adapter.detach()
    await bus.stop()
```

Conversation messages → `message_sent` events; tool calls in messages → `tool_called`; speaker selection by `GroupChatManager` → `delegation_requested`.

---

## 5. Raw OpenAI / Anthropic / arbitrary loop

When you don't have a framework — just an LLM call inside a loop — use the GenericAdapter directly. This is the most flexible path and what every other adapter eventually does.

```python
import asyncio, uuid
from openai import AsyncOpenAI
from office_mcp.adapters.generic import GenericAdapter
from office_mcp.engine.event_bus import EventBus

async def run_one_turn(b, agent_id: str, prompt: str):
    task_id = str(uuid.uuid4())[:8]
    await b.task_created(task_id, prompt[:80], assigned_to=agent_id)
    await b.task_started(task_id, agent_id)
    await b.agent_busy(agent_id, task_id=task_id)

    client = AsyncOpenAI()
    await b.tool_called(agent_id, "openai_chat", {"prompt": prompt[:200]})
    resp = await client.chat.completions.create(
        model="gpt-4", messages=[{"role": "user", "content": prompt}],
    )
    answer = resp.choices[0].message.content
    await b.tool_completed(agent_id, "openai_chat", output=answer[:200])

    # The agent "speaks" — shows up as a speech bubble
    await b.message_sent(from_agent=agent_id, content=answer)

    await b.task_completed(task_id, agent_id, result=answer[:200])
    await b.agent_idle(agent_id)


async def main():
    session_id = await create_session("Custom loop", "custom")
    bus = EventBus(); await bus.start()
    adapter = GenericAdapter(bus, session_id=session_id)
    await adapter.attach()
    b = adapter.event_builder()

    await b.agent_online("planner", "Planner", role="Lead", department="Management")
    await b.agent_online("worker",  "Worker",  role="Doer", department="Engineering")

    # Planner delegates to worker
    await b.delegation_requested("planner", "worker", reason="Implement the spec")
    await run_one_turn(b, "worker", "Write a Python function that reverses a string")

    await bus.stop()
```

Every helper on `event_builder()` validates against the JSON Schema before emission. Bad shapes raise `ValueError` immediately so you catch contract drift early.

### The full builder vocabulary

| Method | Animation in UI |
|---|---|
| `agent_online(id, name, role, department)` | Avatar appears at desk in department |
| `agent_busy(id, task_id)` | Status dot turns yellow |
| `agent_idle(id)` | Status dot turns green |
| `agent_offline(id, reason)` | Avatar disappears |
| `task_created(id, title, assigned_to)` | Card on Task Board |
| `task_started(id, agent_id, title)` | Agent flagged busy on this task |
| `task_completed(id, agent_id, result)` | Agent walks home |
| `task_failed(id, agent_id, error)` | Agent flashes red, fails inspector entry |
| `tool_called(id, name, input)` | Agent walks to **Tool Station**, 🔧 bubble |
| `tool_completed(id, name, output)` | Agent walks home |
| `message_sent(from, content, to=None)` | Speech bubble; if `to` set, walks toward target |
| `delegation_requested(from, to, reason)` | Speech bubble + walk toward target |

---

## Human-in-the-loop control

Once a session is running, the operator can:

| Action | Endpoint | Effect |
|---|---|---|
| Pause | `POST /api/v1/sessions/{id}/control {"action":"pause"}` | Adapters block at next safe checkpoint |
| Resume | `... {"action":"resume"}` | Blocked checkpoints wake |
| Approval | `POST /api/v1/hitl/approvals` | Adapter waits for resolution |
| Inject | `POST /api/v1/hitl/inject` | Instruction queued for next agent poll |
| Manual task | `POST /api/v1/sessions/{id}/tasks` | Card appears on board with `source: "human"` |

In your agent loop, poll for instructions at safe boundaries:

```python
instruction = await adapter.poll_instructions("worker")
if instruction is not None:
    # Inject into the agent's next prompt context however your runtime allows
    extra_prompt = instruction["message"]
```

For pause control, just call `await adapter.check_pause(agent_id)` at any safe boundary in your code (between turns, after tool returns). The Generic adapter's `emit()` already calls it.

---

## Replay & export

After a run finishes:

| URL | Purpose |
|---|---|
| `http://localhost:3000/sessions/<id>` | Live or completed session view |
| `http://localhost:3000/sessions/<id>/replay` | Scrubbable timeline + failure inspector + agent focus |
| `GET /api/v1/sessions/<id>/export` | Self-contained JSON dump |
| `POST /api/v1/sessions/import` | Re-import — replay deterministic |

Exports are full snapshots of the timeline. You can ship one to a colleague and they'll see exactly what you saw.

---

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Agents appear but never move | Your code only emits `agent_online`. Add `task_started` / `tool_called` / `message_sent` to drive movement. |
| No speech bubbles | `message_sent` requires non-empty `content`. Truncated to 60 chars in the bubble. |
| `ValueError: Invalid event` | Payload doesn't match schema. Run `python -c "from office_mcp.engine.validator import validate_payload; print(validate_payload('<type>', {<your payload>}))"` to see exact errors. |
| Frontend shows "Disconnected" | Gateway not running, or `NEXT_PUBLIC_WS_URL` mis-set. Default `ws://localhost:8080/ws`. |
| Events emitted but timeline empty | Recorder not wired — set `bus.set_persist_callback(recorder.record)` and ensure Postgres URL is correct. |

---

## Pattern summary

For any framework you can bridge into Office MCP in three lines:

```python
bus = EventBus(); await bus.start()
adapter = GenericAdapter(bus, session_id=session_id); await adapter.attach()
b = adapter.event_builder()
# ...emit events from your callbacks...
```

The four built-in adapters are just convenience wrappers that do the same thing for you.
