# Phase 7 Live Demo

A self-contained scenario you can watch in the office UI: 4 agents come online, do research, delegate to each other, hit a HITL approval gate, and ship a report. Designed to exercise every visible animation — walking, speech bubbles, status changes, tool stations, and failure markers.

## Run

In three terminals:

```bash
# 1. Backend stack
make dev

# 2. Frontend
cd packages/office-mcp-frontend && npm run dev

# 3. Demo driver
python demos/phase7/demo_live.py
```

The script prints the session URL when it starts:

```
✓ Session created: 7c7e6b9b-…
  Open: http://localhost:3000/sessions/7c7e6b9b-…
```

Open that URL within the first ~2 seconds and you'll catch the agents coming online. The whole run takes ~30 seconds.

## What you should see

| Beat | UI |
|---|---|
| 1 | Four colored circles fade in across the four department zones |
| 2 | Ada turns yellow (busy), walks to the **Tool Station**, 🔧 bubble |
| 3 | Ada walks home, says "Got 17 candidates. Need stats from Dan." |
| 4 | Ada walks toward Dan, "→ dan: Run regression on dataset" bubble |
| 5 | Dan turns yellow, walks to Tool Station, 🔧 bubble |
| 6 | Dan walks toward Ada, replies "Strong correlation. R² = 0.94." |
| 7 | Approval gate fires — session badge shows "paused", Clara has a 🔐 bubble |
| 8 | After 3s the demo auto-approves; Clara starts writing |
| 9 | Clara walks toward Quinn, sends draft for review |
| 10 | Quinn lints the report at the Tool Station; ~40% of runs throw a `tool_failed` so the **Failures** tab gets a row |
| 11 | Quinn walks back, says "LGTM after fixing the broken link." |

After it completes, click the **Failures** tab in the right sidebar (if any failures fired), or open `/sessions/<id>/replay` to scrub the recording.

## What it exercises

- `agent_online`, `agent_busy`, `agent_idle`
- `task_created`, `task_started`, `task_completed`, `tool_failed`
- `tool_called`, `tool_completed` (drives walks to Tool Station)
- `message_sent` with and without `to_agent` (speech bubbles + walks)
- `delegation_requested` (speech bubble + walk)
- `approval_requested` + `approval_resolved` (HITL pause/resume)
- All four department zones populated

## Tweaks

- Slow it down: increase the default beat in `beat()` (top of `demo_live.py`).
- Skip the approval gate: comment out `await scene_approval(c, sid)` in `main()`.
- Force the failure path: change `if random.random() < 0.4` → `if True`.
