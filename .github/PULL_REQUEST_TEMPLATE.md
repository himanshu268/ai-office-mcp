<!-- Thanks for contributing! Fill out what's relevant; remove the rest. -->

## What

<!-- One-sentence summary of the change. -->

## Why

<!-- The problem this solves. Link the issue if there is one (`Closes #123`). -->

## Changes

- …
- …

## Adapter / component

- [ ] Engine (`packages/office-mcp-py`)
- [ ] Gateway (`packages/office-mcp-gateway`)
- [ ] Frontend (`packages/office-mcp-frontend`)
- [ ] Schemas (`packages/office-mcp-shared`)
- [ ] Adapter: crewai / langgraph / autogen / generic
- [ ] Helm / Docker / CI
- [ ] Docs

## Testing

```bash
make lint
make typecheck
make test
make test-integration
cd packages/office-mcp-frontend && npx tsc --noEmit
```

- [ ] Unit tests added / updated
- [ ] Integration tests added / updated
- [ ] Schema sample updated (`tests/test_schema_validation.py::SAMPLE_PAYLOADS`) — if a new event type
- [ ] Frontend typecheck clean

## Screenshots / clips (UI changes)

<!-- Drop a screenshot or short screen recording if anything visible changed. -->

## Checklist

- [ ] Read [CONTRIBUTING.md](../CONTRIBUTING.md)
- [ ] No `console.log` / `print()` debug residue
- [ ] No secrets, credentials, or `.env` files committed
- [ ] CHANGELOG.md updated for user-visible changes
