# Changelog

All notable changes to AI Office MCP. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows [SemVer](https://semver.org/spec/v2.0.0.html).

## [1.0.0] — Unreleased

First stable release.

### Engine

- **EventBus**: schema-validated async pub/sub with sequence numbering and backpressure (drop low-priority events when queue is full).
- **Adapters**: CrewAI (event-bus listeners), LangGraph (`ObservedGraph` proxy), AutoGen (`register_reply` / `register_hook`), Generic (manual emit + fluent builder). All translate framework events into the shared MCP schema.
- **HITL**: `ApprovalGate` (async wait/notify with timeout), `InstructionInjector` (per-agent queues), cooperative `PauseChecker` with optional force-pause (`PauseRequested` exception). Adapters call `check_pause()` at safe boundaries (between tasks/turns/nodes).
- **Replay**: `TimelineRecorder` persists every event; `ReplayEngine` provides seek, range, failure context, agent timelines, and self-contained export/import. Replay is deterministic — re-renders recorded events without re-running agents.
- **Schemas**: shared JSON Schema definitions for every event type. New events: `instruction_injected`. `task_created` carries `source: "agent" | "human"`. `approval_requested` accepts `approval_id` + dict context.

### API

- `POST /api/v1/sessions/{id}/control` — pause / resume / stop.
- `POST /api/v1/sessions/{id}/tasks` — manual task assignment with `source: "human"`.
- `POST /api/v1/hitl/approvals`, `/approvals/{id}/resolve`, `GET /approvals` — approval workflow.
- `POST /api/v1/hitl/inject` — instruction injection (emits `instruction_injected`).
- `GET /api/v1/sessions/{id}/timeline` / `/seek` / `/range` / `/state` — replay queries.
- `GET /api/v1/sessions/{id}/failures` + `/failures/{event_id}/context` — failure inspector.
- `GET /api/v1/sessions/{id}/agents/{agent_id}/timeline` — agent focus mode.
- `GET /api/v1/sessions/{id}/export`, `POST /api/v1/sessions/import` — JSON export/import.

### Frontend

- Live virtual office (PixiJS) with agent panel, task board, activity log.
- HITL controls: `SessionPage` pause/resume + `ApprovalModal` + `InjectPanel` + `CreateTaskDialog`.
- Replay surface (`/sessions/[id]/replay`): `ReplayTimeline` with play/pause/step/0.25×–10× speed and event markers; `FailureInspector` with click-to-seek; `AgentFocus` mode; `ExportImport` buttons.
- Typed REST client (`src/lib/api.ts`) covering all backend endpoints.

### Infra

- Helm chart with `small`, `medium`, `enterprise` value profiles (HPA on the latter).
- Dockerfiles for engine, gateway, frontend.
- `release.yml` GitHub Actions workflow publishes images to GHCR on tag.
- `ci.yml` runs lint + mypy + unit + E2E integration + frontend typecheck/build.

### Tests

- 115 unit tests across event bus, adapters, HITL, pause, replay, schema validation, sequence ordering, registry.
- 6 E2E integration tests cover all four adapters, full HITL flow, and export → import → replay roundtrip determinism. Run without Docker via in-memory Postgres fake.
