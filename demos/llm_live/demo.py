"""LangGraph + LangChain multi-agent demo.

Builds a 3-node LangGraph state machine — Planner → Researcher → Writer —
each node calls an LLM (OpenAI or Anthropic) via LangChain, and every step
streams into the AI Office MCP backend so you can watch the graph traverse
in the virtual office UI.

Usage:
    export OPENAI_API_KEY=sk-...                       # or ANTHROPIC_API_KEY
    python demo.py "Compare Rust and Go for backend services."

Optional flags:
    --provider {openai,anthropic}   auto-detected from env vars
    --model NAME                    override default model
    --api URL                       backend URL (default http://localhost:8000)
    --dry-run                       skip LLM, run with canned responses

The script prints a session URL like:
    → http://localhost:3000/sessions/<id>
Open it in your browser. You'll see:
    - 3 agents (one per LangGraph node) come online in their own rooms
    - Edges between nodes render as `delegation_requested` events
    - Each LLM call shows up as `tool_called` / `tool_completed`
    - Each node's output appears in a comic-style speech bubble
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from typing import Any, TypedDict

import httpx


# ── Graph state ────────────────────────────────────────────────


class GraphState(TypedDict, total=False):
    question: str
    plan: dict[str, str]
    findings: list[str]
    summary: str


# ── Node metadata (matches the office UI's agent rooms) ──────


NODES = {
    "planner": {
        "name": "Pixel Pat",
        "role": "Planner",
        "department": "Management",
        "system": (
            "You are a planner. Given a user question, output a JSON object with "
            "exactly 3 keys: 'topic_a', 'topic_b', 'topic_c'. Each value is a "
            "short researchable subtopic (5-12 words). Output JSON ONLY, no prose."
        ),
    },
    "researcher": {
        "name": "Block Bob",
        "role": "Researcher",
        "department": "Research",
        "system": (
            "You are a researcher. Given a subtopic, write 2-3 sentences of "
            "concrete factual analysis. Be direct. No hedging, no bullets."
        ),
    },
    "writer": {
        "name": "Content Clara",
        "role": "Tech Writer",
        "department": "Marketing",
        "system": (
            "You are a tech writer. Given a question and three research notes, "
            "write a tight 4-5 sentence synthesis. No bullet lists."
        ),
    },
}


# ── Office-MCP REST client ─────────────────────────────────────


class Office:
    """Thin wrapper over the AI Office REST API."""

    def __init__(self, base_url: str) -> None:
        self.base = base_url.rstrip("/")
        self.client = httpx.AsyncClient(timeout=15.0)
        self.session_id: str | None = None

    async def aclose(self) -> None:
        await self.client.aclose()

    async def health(self) -> bool:
        try:
            r = await self.client.get(f"{self.base}/health")
            return r.status_code == 200
        except Exception:
            return False

    async def create_session(self, name: str) -> str:
        r = await self.client.post(
            f"{self.base}/api/v1/sessions",
            json={"name": name, "framework": "langgraph"},
        )
        r.raise_for_status()
        self.session_id = r.json()["id"]
        return self.session_id

    async def emit(
        self, event_type: str, agent_id: str | None, payload: dict[str, Any],
    ) -> None:
        assert self.session_id is not None
        body = {
            "event_type": event_type,
            "agent_id": agent_id,
            "payload": payload,
            "metadata": {"source": "langgraph-demo"},
        }
        r = await self.client.post(
            f"{self.base}/api/v1/sessions/{self.session_id}/events",
            json=body,
        )
        if r.status_code >= 400:
            print(f"[warn] emit {event_type} failed: {r.status_code} {r.text}",
                  file=sys.stderr)

    async def stop(self) -> None:
        if self.session_id is None:
            return
        await self.client.post(
            f"{self.base}/api/v1/sessions/{self.session_id}/control",
            json={"action": "stop"},
        )


# ── LLM factory (LangChain chat models) ─────────────────────


def build_llm(provider: str, model: str) -> Any:
    """Return a LangChain `BaseChatModel` for the chosen provider."""
    if provider == "openai":
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as e:
            raise SystemExit(
                "Missing dep. Install:  pip install langchain-openai"
            ) from e
        return ChatOpenAI(model=model, temperature=0.4)
    if provider == "anthropic":
        try:
            from langchain_anthropic import ChatAnthropic
        except ImportError as e:
            raise SystemExit(
                "Missing dep. Install:  pip install langchain-anthropic"
            ) from e
        return ChatAnthropic(model=model, temperature=0.4, max_tokens=800)
    raise ValueError(f"Unknown provider: {provider}")


class DryLLM:
    """Stand-in chat model for `--dry-run`. Mimics the LangChain interface."""

    async def ainvoke(self, messages: list[Any]) -> Any:
        from types import SimpleNamespace
        sys_msg = next((m.content for m in messages if m.type == "system"), "")
        user = next((m.content for m in messages if m.type == "human"), "")
        if "JSON" in sys_msg and "topic_a" in sys_msg:
            content = json.dumps({
                "topic_a": "Performance under concurrent load",
                "topic_b": "Tooling and developer experience",
                "topic_c": "Memory safety and runtime guarantees",
            })
        elif "researcher" in sys_msg.lower():
            await asyncio.sleep(0.3)
            content = (
                f"Note for {user[:36]}…: It depends on workload, but recent "
                "benchmarks show clear tradeoffs between throughput, latency, "
                "and ergonomics."
            )
        elif "tech writer" in sys_msg.lower():
            content = (
                "Both languages are strong choices for backend services but "
                "trade off different priorities. One favors raw control and "
                "memory safety; the other favors simplicity and fast onboarding. "
                "The right pick depends on team size, latency budget, and the "
                "cost of mistakes in production. Most teams will be happy with "
                "either if the rest of the stack is solid."
            )
        else:
            content = "[dry-run reply]"
        return SimpleNamespace(content=content)


# ── LangGraph nodes ────────────────────────────────────────────
#
# Each node:
#   1. Emits `task_started` + `agent_busy` + `tool_called`
#   2. Calls the LLM
#   3. Emits `tool_completed` + `message_sent` + `task_completed` + `agent_idle`
#
# We thread the office client + llm through via a closure so the nodes can
# stay small.


def make_nodes(office: Office, llm: Any) -> dict[str, Any]:
    from langchain_core.messages import HumanMessage, SystemMessage

    async def run_llm(node_id: str, prompt: str) -> str:
        invocation_id = uuid.uuid4().hex[:8]
        await office.emit("tool_called", node_id, {
            "agent_id": node_id, "tool_name": "llm_chat",
            "tool_input": {"prompt": prompt[:80]},
            "invocation_id": invocation_id,
        })
        t0 = time.time()
        meta = NODES[node_id]
        msgs = [SystemMessage(content=meta["system"]), HumanMessage(content=prompt)]
        resp = await llm.ainvoke(msgs)
        dt = int((time.time() - t0) * 1000)
        text = (resp.content if hasattr(resp, "content") else str(resp)).strip()
        await office.emit("tool_completed", node_id, {
            "agent_id": node_id, "tool_name": "llm_chat",
            "output": text[:200], "duration_ms": dt,
        })
        return text

    async def planner(state: GraphState) -> dict[str, Any]:
        task_id = f"plan-{uuid.uuid4().hex[:6]}"
        await office.emit("task_created", None, {
            "task_id": task_id, "title": "Plan research", "assigned_to": "planner",
        })
        await office.emit("task_started", "planner", {
            "task_id": task_id, "agent_id": "planner", "title": "Plan research",
        })
        await office.emit("agent_busy", "planner", {
            "agent_id": "planner", "task_id": task_id,
        })

        raw = await run_llm("planner", state["question"])
        plan = _safe_json(raw) or {}
        ok = all(k in plan for k in ("topic_a", "topic_b", "topic_c"))
        if not ok:
            await office.emit("task_failed", "planner", {
                "task_id": task_id, "agent_id": "planner",
                "error": "Planner did not return valid JSON plan",
            })
            raise RuntimeError("Planner did not return valid JSON plan")

        await office.emit("message_sent", "planner", {
            "from_agent": "planner",
            "content": (
                f"Three subtopics: A) {plan['topic_a']}; "
                f"B) {plan['topic_b']}; C) {plan['topic_c']}"
            ),
        })
        await office.emit("task_completed", "planner", {
            "task_id": task_id, "agent_id": "planner",
            "result": "3-topic plan ready",
        })
        await office.emit("agent_idle", "planner", {"agent_id": "planner"})
        await office.emit("delegation_requested", "planner", {
            "from_agent": "planner", "to_agent": "researcher",
            "reason": "Research these 3 subtopics",
        })
        return {"plan": plan}

    async def researcher(state: GraphState) -> dict[str, Any]:
        plan = state.get("plan") or {}
        findings: list[str] = []
        for key in ("topic_a", "topic_b", "topic_c"):
            topic = plan.get(key, "")
            task_id = f"r-{key}-{uuid.uuid4().hex[:4]}"
            await office.emit("task_created", None, {
                "task_id": task_id, "title": f"Research: {topic[:50]}",
                "assigned_to": "researcher",
            })
            await office.emit("task_started", "researcher", {
                "task_id": task_id, "agent_id": "researcher", "title": topic[:60],
            })
            await office.emit("agent_busy", "researcher", {
                "agent_id": "researcher", "task_id": task_id,
            })
            finding = await run_llm("researcher", topic)
            await office.emit("message_sent", "researcher", {
                "from_agent": "researcher", "to_agent": "writer",
                "content": finding,
            })
            findings.append(finding)
            await office.emit("task_completed", "researcher", {
                "task_id": task_id, "agent_id": "researcher",
                "result": finding[:120],
            })
        await office.emit("agent_idle", "researcher", {"agent_id": "researcher"})
        await office.emit("delegation_requested", "researcher", {
            "from_agent": "researcher", "to_agent": "writer",
            "reason": "All subtopics researched — please synthesize",
        })
        return {"findings": findings}

    async def writer(state: GraphState) -> dict[str, Any]:
        task_id = f"w-{uuid.uuid4().hex[:6]}"
        await office.emit("task_created", None, {
            "task_id": task_id, "title": "Write final summary",
            "assigned_to": "writer",
        })
        await office.emit("task_started", "writer", {
            "task_id": task_id, "agent_id": "writer", "title": "Write final summary",
        })
        await office.emit("agent_busy", "writer", {
            "agent_id": "writer", "task_id": task_id,
        })
        notes = "\n\n".join(f"- {f}" for f in state.get("findings", []))
        prompt = f"Question: {state['question']}\n\nNotes:\n{notes}"
        summary = await run_llm("writer", prompt)
        await office.emit("message_sent", "writer", {
            "from_agent": "writer", "content": summary,
        })
        await office.emit("task_completed", "writer", {
            "task_id": task_id, "agent_id": "writer",
            "result": "Final summary delivered",
        })
        await office.emit("agent_idle", "writer", {"agent_id": "writer"})
        return {"summary": summary}

    return {"planner": planner, "researcher": researcher, "writer": writer}


def build_graph(office: Office, llm: Any) -> Any:
    """Compile the 3-node LangGraph state machine."""
    try:
        from langgraph.graph import END, StateGraph
    except ImportError as e:
        raise SystemExit(
            "Missing dep. Install:  pip install langgraph"
        ) from e

    nodes = make_nodes(office, llm)
    g = StateGraph(GraphState)
    g.add_node("planner", nodes["planner"])
    g.add_node("researcher", nodes["researcher"])
    g.add_node("writer", nodes["writer"])
    g.set_entry_point("planner")
    g.add_edge("planner", "researcher")
    g.add_edge("researcher", "writer")
    g.add_edge("writer", END)
    return g.compile()


def _safe_json(s: str) -> dict | None:
    s = s.strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s.startswith("json"):
            s = s[4:].strip()
    try:
        return json.loads(s)
    except Exception:
        return None


# ── Orchestration ──────────────────────────────────────────────


async def run(question: str, office: Office, llm: Any) -> None:
    session_id = await office.create_session(name=f"LangGraph · {question[:40]}")

    print(f"\n→ Session: {session_id}")
    print(f"→ Open:   http://localhost:3000/sessions/{session_id}")
    print(f"→ Replay: http://localhost:3000/sessions/{session_id}/replay\n")
    await asyncio.sleep(0.5)

    # Put each LangGraph node online as a virtual employee
    for node_id, meta in NODES.items():
        await office.emit("agent_online", node_id, {
            "agent_id": node_id,
            "name": meta["name"],
            "role": meta["role"],
            "department": meta["department"],
        })
        await asyncio.sleep(0.3)

    graph = build_graph(office, llm)
    final_state = await graph.ainvoke({"question": question})

    await office.stop()

    summary = final_state.get("summary", "")
    print("\n══════════════════ FINAL ══════════════════")
    print(summary)
    print("═══════════════════════════════════════════")
    print(
        f"\nReplay anytime: http://localhost:3000/sessions/{session_id}/replay"
    )


# ── Entry point ────────────────────────────────────────────────


def detect_provider() -> str | None:
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return None


async def amain() -> int:
    p = argparse.ArgumentParser(description="LangGraph + LangChain demo")
    p.add_argument("question", nargs="?",
                   default="Compare Rust and Go for backend services.")
    p.add_argument("--api", default="http://localhost:8000",
                   help="Backend base URL (default http://localhost:8000)")
    p.add_argument("--provider", choices=["openai", "anthropic"])
    p.add_argument("--model")
    p.add_argument("--dry-run", action="store_true",
                   help="Run with canned responses; no API key required")
    args = p.parse_args()

    office = Office(args.api)
    if not await office.health():
        print(f"[fatal] Backend not reachable at {args.api}.\n"
              "Start it first — see demos/llm_live/README.md.", file=sys.stderr)
        await office.aclose()
        return 2

    if args.dry_run:
        llm: Any = DryLLM()
        print("[dry-run] using canned responses (no API key required)")
    else:
        provider = args.provider or detect_provider()
        if not provider:
            print("[fatal] No API key found. Set OPENAI_API_KEY or "
                  "ANTHROPIC_API_KEY, or pass --dry-run.", file=sys.stderr)
            await office.aclose()
            return 2
        model = args.model or (
            "gpt-4o-mini" if provider == "openai"
            else "claude-haiku-4-5-20251001"
        )
        llm = build_llm(provider, model)
        print(f"[llm] provider={provider} model={model}")

    try:
        await run(args.question, office, llm)
    finally:
        await office.aclose()
    return 0


def main() -> None:
    sys.exit(asyncio.run(amain()))


if __name__ == "__main__":
    main()
