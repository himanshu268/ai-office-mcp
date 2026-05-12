# Getting Started

End-to-end runbook: zero → running example in your browser. Reading time ≈ 5 min, setup time ≈ 10 min the first time.

## Contents

1. [What you'll have at the end](#1-what-youll-have-at-the-end)
2. [Prerequisites](#2-prerequisites)
3. [Install the data services](#3-install-the-data-services-postgres--redis)
4. [Set up the backend (engine)](#4-set-up-the-backend-engine)
5. [Set up the frontend](#5-set-up-the-frontend)
6. [Run an example](#6-run-an-example)
7. [What you'll see on the frontend](#7-what-youll-see-on-the-frontend)
8. [Troubleshooting](#8-troubleshooting)
9. [Quick reference](#9-quick-reference)

---

## 1. What you'll have at the end

Four things running on `localhost`:

| Port | Service | What it does |
|---|---|---|
| `5432` | **Postgres** | Stores the timeline of every event |
| `6379` | **Redis** | Live state cache + pub/sub from engine to gateway |
| `8000` | **Engine** (FastAPI) | REST API + WebSocket source; ingests events |
| `3000` | **Frontend** (Next.js) | The virtual-office UI you watch in your browser |

Plus one terminal where you run an **example** (`langgraph_manager`, `crewai_manager`, or `langchain_manager`) that drives a real LLM and streams events into the engine.

---

## 2. Prerequisites

You need:

- **Python ≥ 3.12** (`python3.12 --version`)
- **Node.js ≥ 20** (`node --version`)
- **macOS / Linux** — Windows users should use WSL2
- **Homebrew** on macOS, **apt** / **dnf** on Linux
- **One LLM API key**: DeepSeek (recommended), Gemini, OpenAI, or Anthropic
- Roughly **500 MB** of disk for Postgres + Node modules

If you're missing Python 3.12:
```bash
brew install python@3.12        # macOS
sudo apt install python3.12     # Ubuntu / Debian
```

If you're missing Node 20:
```bash
brew install node@20            # macOS
# or use nvm:  nvm install 20 && nvm use 20
```

---

## 3. Install the data services (Postgres + Redis)

### macOS (Homebrew)

```bash
brew install postgresql@16 redis
brew services start postgresql@16
brew services start redis

# Create the database the engine will use
createdb ai_office_mcp

# Verify both are up
pg_isready                       # → /tmp:5432 - accepting connections
redis-cli ping                   # → PONG
```

### Linux (Debian / Ubuntu)

```bash
sudo apt update
sudo apt install -y postgresql-16 redis-server
sudo systemctl enable --now postgresql redis-server

sudo -u postgres createdb ai_office_mcp
sudo -u postgres createuser -s $USER         # superuser so $USER can connect

pg_isready                       # → accepting connections
redis-cli ping                   # → PONG
```

### Docker (skip the native install)

If you'd rather use Docker:
```bash
make dev                         # spins up Postgres, Redis, engine, gateway
```
Then jump straight to step 5 (frontend). Skip 3 + 4.

---

## 4. Set up the backend (engine)

```bash
cd packages/office-mcp-py

# Virtual env (use Python 3.12)
python3.12 -m venv .venv
source .venv/bin/activate

# Install the package + dev extras
pip install -e ".[dev]"
```

**Required Python libraries (auto-installed by `pip install -e .`):**

| Lib | Why |
|---|---|
| `fastapi` | REST API surface |
| `uvicorn[standard]` | ASGI server |
| `asyncpg` | Postgres driver |
| `redis[hiredis]` | Redis client |
| `pydantic` | Request/response models |
| `jsonschema` | Event payload validation |
| `python-ulid` | Sortable IDs |

**Optional extras** (install per framework if you'll use that adapter):

| Extra | Install | For |
|---|---|---|
| `crewai` | `pip install -e ".[crewai]"` | `CrewAIAdapter` |
| `langgraph` | `pip install -e ".[langgraph]"` | `LangGraphAdapter` |
| `autogen` | `pip install -e ".[autogen]"` | `AutoGenAdapter` |

Start the engine:

```bash
DATABASE_URL="postgresql://$USER@localhost:5432/ai_office_mcp" \
REDIS_URL="redis://localhost:6379" \
uvicorn office_mcp.api.app:create_app --factory --reload --port 8000
```

You should see:
```
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8000
```

Health check in another terminal:
```bash
curl http://localhost:8000/health        # → {"status":"ok"}
```

API docs auto-generate at: **http://localhost:8000/docs**

---

## 5. Set up the frontend

```bash
cd packages/office-mcp-frontend
npm install
```

**Required Node libraries (in `package.json`):**

| Lib | Why |
|---|---|
| `next@16` | App Router + RSC |
| `react@19` | UI |
| `pixi.js@7` | Animated 2D office canvas |
| `typescript` | Type safety |

Start the dev server:

```bash
npm run dev
```

You should see:
```
- Local:        http://localhost:3000
✓ Ready in 247ms
```

Open **http://localhost:3000** in your browser. You'll see:
- Landing page → "Browse Offices" button → lobby
- 3 pre-built demo flows you can click into (research / codegen / support) — these run **without** the backend (pure-frontend playback)

> The pre-built demos run even if the backend is offline. To see your own LLM-driven examples, you need both the backend (step 4) and the example (step 6) running.

---

## 6. Run an example

Three example projects ship in `examples/`. All implement the **same workflow** (manager dispatches research → review → write → review → ship) so you can compare frameworks.

| Example | Framework | When to pick |
|---|---|---|
| `examples/langgraph_manager` | **LangGraph** | Explicit state machine; you want fine control over edges and HITL loops |
| `examples/crewai_manager`    | **CrewAI**    | High-level crew abstraction; manager delegates with built-in CrewAI tools |
| `examples/langchain_manager` | **LangChain** | Single agent loop where sub-agents are exposed as tools |

### Pick one and run it (LangGraph shown)

```bash
cd examples/langgraph_manager

# Own venv per example (recommended — keeps deps isolated)
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Set ONE LLM API key (auto-detected)
export DEEPSEEK_API_KEY=sk-...              # recommended — cheap + fast
#   or:  export GOOGLE_API_KEY=...          # Gemini 2.0 Flash
#   or:  export OPENAI_API_KEY=sk-...       # GPT-4o-mini
#   or:  export ANTHROPIC_API_KEY=sk-ant-...

# Go
python main.py "How do CRDTs handle concurrent edits in offline-first apps?"
```

**Libraries each example installs (from `requirements.txt`):**

| Example | Extra libs |
|---|---|
| `langgraph_manager` | `langgraph`, `langchain-core`, `langchain-openai`, `langchain-google-genai`, `langchain-anthropic`, `httpx`, `office-mcp` (editable) |
| `crewai_manager` | `crewai`, `crewai-tools`, providers + httpx + office-mcp |
| `langchain_manager` | `langchain`, `langchain-core`, providers + httpx + office-mcp |

DeepSeek goes through `langchain-openai` (OpenAI-compatible API at `api.deepseek.com/v1`) — no extra package needed.

### When the example starts, you'll see:

```
[llm] provider=deepseek model=deepseek-chat

→ Session: 4f3e9a1c-…
→ Open:   http://localhost:3000/sessions/4f3e9a1c-…
→ Replay: http://localhost:3000/sessions/4f3e9a1c-…/replay
```

**Copy the "Open" URL into your browser** to watch the office UI render the run in real time.

---

## 7. What you'll see on the frontend

When you open the session URL:

1. **Three agents come online** — Maya (Manager), Riku (Researcher), Wren (Writer) — each in their own labeled office room with a wooden name plate above the door.
2. **Manager** sits at her desk, talks to herself in a speech bubble ("Scoping the topic…"), then walks toward the Researcher's door.
3. **Researcher** goes busy (yellow status dot). A `tool_called` event fires → researcher walks to the **Tool Station** (anvil + furnace + crafting table). LLM returns → speech bubble shows the findings. Walks back to her desk.
4. **Manager** reviews findings, walks to the Writer with a "Here's what we found" bubble.
5. **Writer** drafts, returns to manager.
6. **If anyone gets stuck**, an **Approval Modal** pops up over the canvas asking you (the human) to answer. Click Approve / Reject / Modify.
7. The final answer prints in your terminal **and** appears in the office's activity log.

**Side panels:**

- **Left**: Agent panel (list of all agents + status) and the **Inject Instruction** form — pick any agent, type a message, send → that agent shows a 💬 bubble. Click the `◀` button to collapse the panel.
- **Right**: tabs for **Activity** (scrolling event feed) and **Tasks** (Kanban board of all tasks). Collapse with the `▶` button.
- **Top center**: dropdown to switch to another office mid-stream.
- **Top right**: pause/resume + connection status.

**After the run:**

Open `http://localhost:3000/sessions/<id>/replay` to scrub through the timeline at 0.25×–10× speed, jump to failures, switch to agent focus mode (one agent highlighted, others dimmed), or export the run as JSON.

---

## 8. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `Backend not reachable at http://localhost:8000` | Engine not running | `cd packages/office-mcp-py && source .venv/bin/activate && uvicorn …` (step 4) |
| `connection refused` to Postgres | Postgres not running | `brew services start postgresql@16` |
| `connection refused` to Redis | Redis not running | `brew services start redis` |
| Frontend page is blank or shows old data | Browser cached an older bundle | Hard refresh: ⌘+Shift+R (mac) / Ctrl+Shift+R (linux) |
| `ModuleNotFoundError: langchain_openai` | Example deps not installed | `pip install -r requirements.txt` inside the example dir |
| `Planner did not return valid JSON plan` | Smaller models occasionally drift | Pass `--model gpt-4o` or use Gemini 2.0 Flash |
| Agents appear but don't move/talk | Frontend missed a WS event | Refresh page; the page also replays from Postgres on load |
| Approval modal stuck on screen | Example process exited mid-approval | Reload page; click ✕ on the modal |
| `psql: command not found` after brew install | Postgres not in PATH | `echo 'export PATH="/opt/homebrew/opt/postgresql@16/bin:$PATH"' >> ~/.zshrc && source ~/.zshrc` |
| `port 3000 already in use` | Old Next dev server | `lsof -ti :3000 \| xargs kill` then `npm run dev` |
| Replay shows agents but no animation | Browser tab was backgrounded mid-run | Open the Replay URL instead of the live URL |

### Verifying each service independently

```bash
pg_isready                                          # Postgres
redis-cli ping                                      # Redis
curl http://localhost:8000/health                   # Engine
curl http://localhost:3000 -o /dev/null -s -w "%{http_code}\n"   # Frontend
```

All four should respond `0` exit / `PONG` / `{"status":"ok"}` / `200`.

---

## 9. Quick reference

### One-time install

```bash
# Services
brew install postgresql@16 redis
brew services start postgresql@16 redis
createdb ai_office_mcp

# Backend
cd packages/office-mcp-py
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Frontend
cd ../office-mcp-frontend
npm install
```

### Every time you want to run the demo

Open **three terminals**, all from the repo root.

**Terminal 1 — backend:**
```bash
cd packages/office-mcp-py
source .venv/bin/activate
DATABASE_URL="postgresql://$USER@localhost:5432/ai_office_mcp" \
REDIS_URL="redis://localhost:6379" \
uvicorn office_mcp.api.app:create_app --factory --reload --port 8000
```

**Terminal 2 — frontend:**
```bash
cd packages/office-mcp-frontend
npm run dev
```

**Terminal 3 — example:**
```bash
cd examples/langgraph_manager        # or crewai_manager / langchain_manager
source .venv/bin/activate            # first time:  python3.12 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
export DEEPSEEK_API_KEY=sk-...
python main.py "your topic here"
```

Open the URL it prints in your browser.

---

## Next steps

- Skim **[docs/integrations.md](docs/integrations.md)** for the full per-framework reference (LangChain callbacks, OpenAI Assistants, raw loops).
- Read **[docs/architecture.md](docs/architecture.md)** for how the engine, gateway, and frontend talk to each other.
- Open an issue or PR if anything in this runbook drifts — see **[CONTRIBUTING.md](CONTRIBUTING.md)**.
