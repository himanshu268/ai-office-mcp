# 🏢 AI Office MCP

> **See your AI agents work in a Minecraft-style virtual office.** Watch them sit at their desks, walk to the Tool Station to call APIs, and chat with each other in pixel-art speech bubbles — all driven by your real CrewAI / LangGraph / AutoGen / custom code.

[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/)
[![Node 20+](https://img.shields.io/badge/node-20+-green.svg)](https://nodejs.org/)
[![Tests](https://img.shields.io/badge/tests-121%20passing-brightgreen.svg)](#testing)
[![Status](https://img.shields.io/badge/status-v1.0--beta-orange.svg)](CHANGELOG.md)

> 🚀 **New here? Read [GETTING_STARTED.md](GETTING_STARTED.md)** — zero to running example in 10 minutes (libs, services, backend, frontend, example).

---

## What it does

```
┌───────────────────────────────────────────────────────────┐
│  AI OFFICE — RESEARCH FLOW                       [paused] │
├───────────────────────────────────────────────────────────┤
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐  │
│  │ Dr. Ada  │  │ Data Dan │  │  Clara   │  │  Quinn   │  │
│  │  Lead    │  │  Data    │  │  Tech    │  │  Quality │  │
│  │ Research │  │ Analyst  │  │  Writer  │  │   Lead   │  │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘  │
│   [💬 Got 15      [🔧 Using                              │
│    candidates.     pandas_                                │
│    Need stats]     regression()]                          │
│                                                            │
│  ┌─────────────┐ ┌─────────────┐ ┌──────────────────┐    │
│  │ MEETING ROOM│ │ TOOL STATION│ │ KNOWLEDGE CENTER │    │
│  │  ⊙─table─⊙  │ │ 🔥anvil 🛠 │ │ 📚📚📚 globe 🪜 │    │
│  └─────────────┘ └─────────────┘ └──────────────────┘    │
└───────────────────────────────────────────────────────────┘
```

Each agent gets a **labeled office** with their name + role on a wooden door plate. They sit at desks with green CRT monitors. When `tool_called` fires they walk to the Tool Station (Minecraft-style anvil + furnace + crafting table). When `message_sent` fires the speaker walks toward the recipient and a comic-style speech bubble pops up showing the actual message content. When `approval_requested` fires the session pauses and a dialog asks you to approve / reject / modify.

Replay any past session at 0.25× to 10× speed. Click any failure to seek the timeline. Export a session as JSON, import it back, replay identically.

---

## Why

LLM agent runs are normally invisible terminal output. AI Office turns them into a workplace you can **watch, pause, debug, and replay**. Useful for:

- **Debugging multi-agent flows** — see who's blocking who, who's waiting on a tool, where messages get lost
- **Demos for stakeholders** — non-technical viewers grok "what's the AI doing right now?" in seconds
- **Post-mortems** — replay the exact sequence of events with a step-through inspector and failure context
- **HITL workflows** — pause an agent before a destructive action, approve / reject / modify in the browser

---

## Supported frameworks

| Framework | Adapter | Captures | Quickstart |
|---|---|---|---|
| **CrewAI** | `office_mcp.adapters.crewai.CrewAIAdapter` | Crew kickoff, tasks, delegation, tool use, errors | [docs/quickstarts/crewai.md](docs/quickstarts/crewai.md) |
| **LangGraph** | `office_mcp.adapters.langgraph.LangGraphAdapter` | Node entry/exit, edge traversal (incl. conditional), state diffs | [docs/quickstarts/langgraph.md](docs/quickstarts/langgraph.md) |
| **AutoGen** | `office_mcp.adapters.autogen.AutoGenAdapter` | Replies, tool calls, group-chat speaker selection | [docs/quickstarts/autogen.md](docs/quickstarts/autogen.md) |
| **LangChain** (executors, agents) | `GenericAdapter` + `BaseCallbackHandler` snippet | Tool calls, agent steps, chain finishes — see integration guide | [docs/integrations.md#langchain-runnable-agents](docs/integrations.md) |
| **OpenAI Assistants API / function calling** | `GenericAdapter` | Manual `emit()` per turn / tool — see integration guide | [docs/integrations.md#raw-openai--anthropic-loops](docs/integrations.md) |
| **Anything else (custom Python)** | `office_mcp.adapters.generic.GenericAdapter` | Whatever you `emit()` | [docs/quickstarts/generic.md](docs/quickstarts/generic.md) |

The full integration guide with copy-paste examples for **LangChain agents, LangGraph state machines, AutoGen group chats, CrewAI crews, and raw OpenAI / Anthropic loops** lives in [docs/integrations.md](docs/integrations.md).

---

## 60-second quickstart (no Docker, no Postgres — just looks)

You can browse the **frontend-only demo** with zero backend. Three pre-built offices ship in the source tree:

```bash
git clone https://github.com/your-org/ai-office-mcp.git
cd ai-office-mcp/packages/office-mcp-frontend
npm install
npm run dev
# Open http://localhost:3000/sessions
```

Click any of the three offices in the lobby:

- 🔬 **AI Research Workflow** — 4 agents, arxiv search, regression, HITL approval gate
- 💻 **Code Generation Pipeline** — plan → code → test (with a failure + retry) → docs
- 🎧 **Customer Support Triage** — intake → KB lookup → escalation with an approval modal

Use the dropdown in the header to switch offices mid-stream. Use the `◀ ▶` toggles to collapse the side panels for full-screen canvas.

---

## Full quickstart (real backend)

```bash
# 1. Persistence layer (pick one)
brew install postgresql@16 redis           # native macOS — no Docker
brew services start postgresql@16 redis
createdb ai_office_mcp

# OR

make dev                                   # Docker compose (Postgres + Redis + engine + gateway)

# 2. Engine (Python)
cd packages/office-mcp-py
uv sync --all-extras
uv run uvicorn office_mcp.api.app:create_app --factory --reload --port 8000

# 3. Frontend
cd packages/office-mcp-frontend
npm install
npm run dev                                # http://localhost:3000

# 4. Drive a real session
python demos/phase7/demo_live.py           # creates a session, emits ~30 events, prints URL
```

Open the URL the demo prints — agents come online one by one, walk between rooms, talk to each other. Pause / inject instructions / approve via the side panels.

---

## How to wire it into YOUR code

> Full per-framework guide: **[docs/integrations.md](docs/integrations.md)** — has copy-paste blocks for LangChain, LangGraph, AutoGen, CrewAI, raw OpenAI loops, FastAPI background jobs, and more.

### CrewAI

```python
from crewai import Crew
from office_mcp.adapters.crewai import CrewAIAdapter
from office_mcp.engine.event_bus import EventBus

bus = EventBus(); await bus.start()
adapter = CrewAIAdapter(bus, session_id="my-crew")
await adapter.attach(crew)        # zero changes to your crew code
result = crew.kickoff()
await adapter.detach()
```

What you see in the office: each `Agent` becomes a virtual employee with their own room. `Task` start → agent goes busy + speech bubble with task title. `ToolUsageStarted` → agent walks to Tool Station. `Delegate work to coworker` → walks toward target with a `Hey {name}, ...` bubble.

### LangGraph

```python
from office_mcp.adapters.langgraph import LangGraphAdapter

adapter = LangGraphAdapter(bus, session_id="my-graph")
observed = await adapter.attach(compiled_graph)   # returns proxy
result = await observed.ainvoke({"input": "..."})
```

Each graph node renders as a virtual agent (`node-{name}`). Node entry → `task_started`. Conditional edges → `delegation_requested` with the conditional flag set in metadata. State diffs flow through to the activity log.

### AutoGen

```python
from office_mcp.adapters.autogen import AutoGenAdapter

adapter = AutoGenAdapter(bus, session_id="my-chat")
await adapter.attach([alice, bob, manager])      # ConversableAgent list
alice.initiate_chat(bob, message="Hi Bob…")
```

`register_reply` hook → `message_sent` events render as speech bubbles. `process_message_before_send` hook → `tool_called` when a message contains `tool_calls`. `GroupChatManager` speaker selection → `delegation_requested`.

### Anything else (LangChain, OpenAI Assistants, custom loops)

```python
from office_mcp.adapters.generic import GenericAdapter

adapter = GenericAdapter(bus, session_id="custom-run")
await adapter.attach()
b = adapter.event_builder()

await b.agent_online("planner", "Pat", role="Planner")
await b.task_started("t1", "planner", title="Outline doc")
await b.tool_called("planner", "web_search", {"q": "AI safety"})
# … keep emitting as your loop progresses
```

The generic adapter validates every payload against shared JSON Schema before emit, so invalid events fail loudly instead of silently breaking the UI.

---

## What you can do in the frontend

| Surface | Path | What it does |
|---|---|---|
| **Lobby** | `/sessions` | Browse all offices (flows). Click to enter. |
| **Live office** | `/sessions/<id>` | Watch agents work in real time. Pause / resume. Inject instructions. |
| **Replay** | `/sessions/<id>/replay` | Scrub timeline. 0.25×–10× playback. Step-through inspector. Click failures to seek. Agent focus mode. Export / import JSON. |
| **Approval modal** | (auto) | When `approval_requested` fires, modal blocks playback. Approve / reject / modify. |
| **Activity log** | (right panel) | Scrolling event feed with timestamps + payload preview. |
| **Task board** | (right panel) | Kanban: pending / in-progress / done / failed. |
| **Inject panel** | (left panel) | Pick agent, type a message, send → agent emits `instruction_injected` and a 💬 bubble appears over them. |

Every event is recorded; replay is deterministic — re-running a recorded session shows agents move and talk in the exact same sequence.

---

## Architecture

```
┌──────────────────┐      ┌──────────────────┐      ┌──────────────────┐
│  Your agent code │      │  MCP Engine      │      │ Frontend         │
│  (CrewAI /       │ ───► │  (Python +       │ ───► │ (Next.js +       │
│  LangGraph /     │      │  FastAPI +       │      │ PixiJS)          │
│  AutoGen /       │      │  asyncio)        │      │                  │
│  Custom)         │      │                  │      │                  │
└──────────────────┘      └────┬─────────────┘      └────────▲─────────┘
                               │                              │
                       ┌───────▼──────┐  Pub/Sub      ┌──────┴───────┐
                       │  Postgres    │ ◄──────────►  │  Gateway     │
                       │ (timeline)   │    Redis      │  (Node.js    │
                       └──────────────┘               │  WS / SSE)   │
                                                      └──────────────┘
```

Full architecture deep-dive: **[docs/architecture.md](docs/architecture.md)**.

---

## Documentation

| Topic | Path |
|---|---|
| **Integrations — every framework, copy-paste code** | [docs/integrations.md](docs/integrations.md) |
| Architecture overview | [docs/architecture.md](docs/architecture.md) |
| Deployment (Docker / Helm / native) | [docs/deployment.md](docs/deployment.md) |
| CrewAI quickstart | [docs/quickstarts/crewai.md](docs/quickstarts/crewai.md) |
| LangGraph quickstart | [docs/quickstarts/langgraph.md](docs/quickstarts/langgraph.md) |
| AutoGen quickstart | [docs/quickstarts/autogen.md](docs/quickstarts/autogen.md) |
| Generic / custom loop quickstart | [docs/quickstarts/generic.md](docs/quickstarts/generic.md) |
| Live demo walk-through | [demos/phase7/README.md](demos/phase7/README.md) |
| Contributing | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Security policy | [SECURITY.md](SECURITY.md) |
| Code of conduct | [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) |
| Changelog | [CHANGELOG.md](CHANGELOG.md) |

API reference auto-generates from FastAPI's OpenAPI at `http://localhost:8000/docs`.

---

## Project layout

```
ai-office-mcp/
├── packages/
│   ├── office-mcp-py/            # Python engine + adapters + replay
│   ├── office-mcp-gateway/       # Node WebSocket / SSE fanout
│   ├── office-mcp-frontend/      # Next.js + PixiJS UI
│   └── office-mcp-shared/        # JSON Schema (event contract)
├── infra/
│   ├── compose/                  # docker-compose.dev.yml
│   ├── docker/                   # Dockerfile.python / .gateway / .frontend
│   └── helm/ai-office-mcp/       # Helm chart (small/medium/enterprise)
├── demos/
│   ├── phase1/  phase2/          # Earlier scaffolding demos
│   └── phase7/                   # Live end-to-end demo
├── docs/                         # Architecture, deployment, integrations
└── tests/integration/            # Cross-package E2E tests
```

---

## Testing

```bash
make test               # 115 unit tests
make test-integration   # 6 E2E tests (no Docker required)
cd packages/office-mcp-frontend && npx tsc --noEmit
```

CI runs all of the above plus lint + mypy on every PR.

---

## Comparison

| | AI Office | LangSmith | Helicone | OpenTelemetry |
|---|---|---|---|---|
| Multi-agent visualization | ✅ Pixel office | ⚠ Trace tree | ❌ | ❌ |
| Pause / approve / inject (HITL) | ✅ Built-in | ❌ | ❌ | ❌ |
| Replay | ✅ Deterministic, 0.25–10× | ⚠ Read-only | ❌ | ⚠ |
| Self-hosted | ✅ MIT, single repo | ❌ Hosted | ❌ Hosted | ✅ |
| Framework-native (no SDK rewrite) | ✅ Adapters | ✅ | ✅ | ✅ |
| Schema-validated event contract | ✅ JSON Schema | ❌ | ❌ | ✅ |
| Animated UI | ✅ PixiJS, Minecraft style | ❌ Tables | ❌ Tables | ❌ |

---

## Roadmap

- [ ] First-class **LangChain Runnable** adapter (currently via Generic + callback shim)
- [ ] Custom room layouts per flow (load from JSON)
- [ ] Time-travel replay that re-renders agent state at arbitrary timestamps
- [ ] Multi-tenant auth (currently single-tenant)
- [ ] Sprite/skin customization per agent (upload PNG)
- [ ] Browser-side recorder (capture → MP4 of the office)

Track progress in [GitHub issues](../../issues). Contributions welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Status

**v1.0-beta.** Four adapters covered by E2E tests in CI. Replay determinism verified end-to-end. Helm chart ships small / medium / enterprise profiles. Frontend works without a backend (3 demo flows shipped). Backend works without Docker (native Postgres + Redis path documented).

## License

[MIT](LICENSE) — use it commercially, modify, fork freely. No attribution required, but appreciated.

## Citation

```bibtex
@software{ai_office_mcp,
  title  = {AI Office MCP: Multi-agent Coordination Platform},
  year   = {2026},
  url    = {https://github.com/your-org/ai-office-mcp}
}
```
