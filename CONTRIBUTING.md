# Contributing

Thanks for your interest in AI Office MCP. This guide covers the basics of getting set up and submitting changes.

## Development setup

```bash
git clone <repo>
cd ai-office-mcp

# Backend
cd packages/office-mcp-py && uv sync --all-extras && cd -

# Frontend
cd packages/office-mcp-frontend && npm install && cd -

# Stack
make dev
```

## Tests

Run before every PR:

```bash
make lint             # ruff
make typecheck        # mypy strict
make test             # unit tests
make test-integration # E2E tests (no Docker required)
cd packages/office-mcp-frontend && npx tsc --noEmit
```

## Code style

- **Python**: ruff for lint + format, mypy strict. Line length 100. Follow existing module layout.
- **TypeScript**: project tsconfig is strict; no `any` without an explicit reason in the diff.
- Don't write comments that restate what the code says. Save comments for non-obvious "why".

## Adding an event type

1. Add the payload definition to a JSON Schema file under `packages/office-mcp-shared/schemas/events/`.
2. Register the new type in `office_mcp/engine/validator.py` (`EVENT_TYPE_SCHEMA_MAP`). Mark it undroppable if it must always be delivered.
3. Add a sample payload to `tests/test_schema_validation.py::SAMPLE_PAYLOADS`.
4. Wire emission into the relevant adapter or route.
5. Update consumers: `event-store.ts` for live UI state, `ActivityLog.tsx` icons, replay marker color in `ReplayTimeline.tsx`.

## Adding an adapter

1. Subclass `BaseAdapter` in `office_mcp/adapters/<framework>.py`.
2. Implement `attach()`, `detach()`, `adapter_name`, `framework_name`.
3. Translate framework events → `safe_emit(self._make_event(...))`.
4. Insert `await self.check_pause(agent_id)` (or `check_pause_sync`) at safe boundaries — between tasks/turns/nodes — for HITL pause.
5. Add a contract test under `tests/test_adapter_contracts.py` and an E2E flow under `tests/integration/`.
6. Add a quickstart doc under `docs/quickstarts/`.

## PR checklist

- [ ] Tests cover the change
- [ ] Lint + typecheck clean
- [ ] Schema changes accompanied by SAMPLE_PAYLOADS update
- [ ] User-visible behavior described in the PR body
- [ ] No `console.log` / `print()` debug residue

## License

By contributing you agree your contributions will be licensed under the MIT license that covers this project.
