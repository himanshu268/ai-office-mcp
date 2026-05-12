# Architecture Overview

## System layout

```
┌──────────────────┐      ┌──────────────────┐      ┌──────────────────┐
│  Agent runtime   │      │   MCP Engine     │      │    Frontend      │
│  (CrewAI /       │ ───► │  (Python /       │ ───► │   (Next.js +     │
│  LangGraph /     │      │   FastAPI)       │      │   PixiJS)        │
│  AutoGen /       │      │                  │      │                  │
│  Generic)        │      │                  │      │                  │
└──────────────────┘      └──────┬───────────┘      └────────▲─────────┘
                                 │                            │
                          ┌──────▼──────┐  Pub/Sub     ┌──────┴───────┐
                          │  Postgres   │  ◄──────────►│   Gateway     │
                          │ (timeline)  │     Redis    │   (Node.js    │
                          └─────────────┘              │   WS / SSE)  │
                                                       └───────────────┘
```

## Components

### Engine — `packages/office-mcp-py/`

- **EventBus** (`engine/event_bus.py`): in-process async pub/sub with schema validation, sequence numbering, and backpressure (drop low-priority events when queue is full).
- **Adapters** (`adapters/`): hook into framework runtimes and translate native events into MCP events.
  - `generic.py` — manual emit / fluent builder
  - `crewai.py` — `crewai.events` listeners
  - `langgraph.py` — `ObservedGraph` proxy + node streaming
  - `autogen.py` — `register_reply` / `register_hook`
- **HITL** (`engine/hitl.py`): approval gate (async wait/notify) + instruction injection (per-agent queues).
- **Pause** (`engine/pause.py`): cooperative pause checker; adapters call `check_pause()` at safe boundaries. Force pause (opt-in) raises `PauseRequested`.
- **Replay** (`replay/`): `TimelineRecorder` persists every event; `ReplayEngine` provides seek, range, failure context, agent timelines, and export/import.
- **Persistence** (`persistence/`): `PostgresStore` (timeline of record), `RedisStore` (live state cache + pause flags + pub/sub).

### Gateway — `packages/office-mcp-gateway/`

Node.js. Subscribes to Redis pub/sub, fans events out to browsers over WebSocket and SSE. Maintains per-session sequence ordering and gap detection.

### Frontend — `packages/office-mcp-frontend/`

Next.js (App Router). Live view, replay view, HITL controls.

- `pixi/OfficeCanvas.ts` — virtual office rendered with PixiJS sprites.
- `lib/event-store.ts` — client-side state derived from the event stream.
- `components/replay/` — replay timeline, failure inspector, agent focus, export/import.
- `components/ui/ApprovalModal.tsx`, `InjectPanel.tsx`, `CreateTaskDialog.tsx` — HITL surfaces.

### Schemas — `packages/office-mcp-shared/`

JSON Schema definitions for every event type. Both Python (jsonschema) and TypeScript (json-schema-to-typescript) consume the same source of truth.

## Event flow

1. Adapter calls `safe_emit(event)`.
2. EventBus validates payload against `events/<category>.json`.
3. Sequence number assigned per `(session_id, agent_id)`.
4. Event placed on queue (drops with `backpressure_drop` if full and droppable).
5. Subscribers fired; `TimelineRecorder` writes to Postgres; Redis publishes to gateway.
6. Gateway re-publishes to subscribed browsers; frontend `EventStore` updates derived state.

## HITL flow

1. Operator pauses via `POST /sessions/{id}/control` → `paused_by: human` event + Redis pause flag set.
2. Each adapter, at its next safe checkpoint, blocks on `pause_checker.check()`.
3. Operator approves/injects via REST → `approval_resolved` / `instruction_injected` event + pause flag cleared + `signal_resume()` wakes blocked checkpoints.

## Replay determinism

Replay re-renders the persisted event stream through the same `EventStore` and `OfficeCanvas` used live. Agents are not re-executed — playback is deterministic over the recorded timeline. `export_session` produces a self-contained JSON; `import_session` creates a new session id whose replay matches the original.
