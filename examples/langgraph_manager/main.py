"""LangGraph manager-orchestrated workflow.

Topology:

    USER ──► MANAGER ──► RESEARCHER ──► MANAGER ──► WRITER ──► MANAGER ──► USER
              │   ▲           │           │   ▲       │
              │   └───────────┘           │   └───────┘
              │   (researcher needs       │   (writer needs
              │    clarification)         │    clarification)
              │
              └─► HUMAN-IN-THE-LOOP if manager itself can't answer

Manager owns the conversation: it scopes the topic, dispatches to research,
reviews findings, hands the brief to the writer, reviews the draft, and
returns the final result. If a sub-agent has a question the manager can't
answer from context, the graph fires `approval_requested` so a human
operator unblocks it from the office UI.

Run:
    cd examples/langgraph_manager
    pip install -r requirements.txt
    export DEEPSEEK_API_KEY=sk-...        # or GOOGLE_API_KEY, OPENAI_API_KEY, ...
    python main.py "How do CRDTs handle concurrent edits in offline-first apps?"

Open the printed http://localhost:3000/sessions/<id> URL in your browser.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import Any, TypedDict

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

# Make the `_shared` helpers importable when running from this directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from langchain_core.messages import HumanMessage, SystemMessage  # noqa: E402
from langgraph.graph import END, StateGraph                       # noqa: E402

from llm import build_llm, detect_provider, default_model         # noqa: E402
from office_bridge import OfficeBridge                            # noqa: E402


# ── Roles ──────────────────────────────────────────────────────


ROLES: dict[str, dict[str, str]] = {
    "manager": {
        "name": "Maya Manager",
        "role": "Project Manager",
        "department": "Management",
        "system": (
            "You are Maya, a project manager. Your job: scope a topic, plan "
            "research, review findings, and hand a clean brief to the writer. "
            "When you produce structured output, return JSON only — no prose."
        ),
    },
    "researcher": {
        "name": "Riku Researcher",
        "role": "Researcher",
        "department": "Research",
        "system": (
            "You are Riku, a domain researcher. Given a research brief, return "
            "a structured JSON object with 'findings' (array of 3-5 fact "
            "strings) and 'open_questions' (array, may be empty). "
            "If the brief is ambiguous, leave findings empty and put your "
            "ONE blocking question in open_questions[0]. Output JSON only."
        ),
    },
    "writer": {
        "name": "Wren Writer",
        "role": "Content Writer",
        "department": "Marketing",
        "system": (
            "You are Wren, a content writer. Given a topic and research "
            "findings, return a JSON object with 'draft' (a 5-7 sentence "
            "well-written summary) and 'questions' (array of clarifying "
            "questions for the manager, may be empty). "
            "If you can write the draft confidently, leave questions empty. "
            "Output JSON only."
        ),
    },
}


# ── Graph state ────────────────────────────────────────────────


class GraphState(TypedDict, total=False):
    topic: str
    brief: str
    research: dict[str, Any]
    draft: str
    final: str
    # HITL
    pending_question: str
    pending_from: str
    human_answer: str


# ── LLM helper that emits tool_called/tool_completed ──────────


def make_llm_runner(bridge: OfficeBridge, llm: Any):
    async def run(agent_id: str, prompt: str) -> str:
        invocation_id = uuid.uuid4().hex[:8]
        await bridge.emit("tool_called", agent_id, {
            "agent_id": agent_id,
            "tool_name": "llm_chat",
            "tool_input": {"prompt": prompt[:120]},
            "invocation_id": invocation_id,
        })
        meta = ROLES[agent_id]
        msgs = [SystemMessage(content=meta["system"]), HumanMessage(content=prompt)]
        resp = await llm.ainvoke(msgs)
        text = (resp.content if hasattr(resp, "content") else str(resp)).strip()
        await bridge.emit("tool_completed", agent_id, {
            "agent_id": agent_id,
            "tool_name": "llm_chat",
            "output": text,
        })
        return text

    return run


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


# ── Human-in-the-loop helper ───────────────────────────────────


async def ask_human(
    bridge: OfficeBridge, manager_id: str, from_agent: str, question: str,
) -> str:
    """Surface an approval_requested and wait for an answer from the terminal.

    In a real deployment the same `approval_requested` event would surface in
    the office UI's Approval Modal; the operator types an answer and clicks
    "Modify & Approve". Here we just block on stdin so the example works
    standalone.
    """
    await bridge.emit("approval_requested", manager_id, {
        "approval_id": f"esc-{uuid.uuid4().hex[:6]}",
        "agent_id": manager_id,
        "action": f"{from_agent} blocked. Question: {question}",
        "context": {"from": from_agent, "question": question},
    })
    print(f"\n[HITL] {from_agent} → {manager_id}: {question}")
    answer = input("Your answer (Enter to skip): ").strip() or "use your best judgment"
    await bridge.emit("approval_resolved", manager_id, {
        "decision": "modified",
        "modified_action": answer,
        "resolved_by": "human",
    })
    return answer


# ── Nodes ──────────────────────────────────────────────────────


def make_nodes(bridge: OfficeBridge, llm: Any):
    run = make_llm_runner(bridge, llm)

    async def manager_scope(state: GraphState) -> dict[str, Any]:
        """Manager turns the user topic into a research brief."""
        tid = f"scope-{uuid.uuid4().hex[:6]}"
        await bridge.emit("task_created", None, {
            "task_id": tid, "title": "Scope the topic", "assigned_to": "manager",
        })
        await bridge.emit("task_started", "manager", {
            "task_id": tid, "agent_id": "manager", "title": "Scope topic",
        })
        await bridge.emit("agent_busy", "manager", {
            "agent_id": "manager", "task_id": tid,
        })

        prompt = (
            f"User topic: {state['topic']}\n\n"
            "Write a SHORT research brief (2-3 sentences) that defines what "
            "we want to learn, the angle, and the audience. Plain prose. "
            "Do not output JSON for this step."
        )
        brief = await run("manager", prompt)

        await bridge.emit("message_sent", "manager", {
            "from_agent": "manager",
            "content": f"Research brief: {brief}",
        })
        await bridge.emit("delegation_requested", "manager", {
            "from_agent": "manager", "to_agent": "researcher",
            "reason": "Research this brief",
        })
        await bridge.emit("task_completed", "manager", {
            "task_id": tid, "agent_id": "manager", "result": brief,
        })
        await bridge.emit("agent_idle", "manager", {"agent_id": "manager"})
        return {"brief": brief}

    async def researcher_node(state: GraphState) -> dict[str, Any]:
        """Researcher answers OR escalates back to manager."""
        tid = f"research-{uuid.uuid4().hex[:6]}"
        await bridge.emit("task_created", None, {
            "task_id": tid, "title": "Research brief",
            "assigned_to": "researcher",
        })
        await bridge.emit("task_started", "researcher", {
            "task_id": tid, "agent_id": "researcher", "title": "Research",
        })
        await bridge.emit("agent_busy", "researcher", {
            "agent_id": "researcher", "task_id": tid,
        })

        prompt = (
            f"Research brief from manager:\n{state['brief']}\n\n"
            f"Original user topic: {state['topic']}"
        )
        if state.get("human_answer"):
            prompt += f"\n\nManager's clarification: {state['human_answer']}"

        raw = await run("researcher", prompt)
        parsed = _safe_json(raw) or {"findings": [], "open_questions": [raw[:120]]}
        findings = parsed.get("findings") or []
        open_qs = parsed.get("open_questions") or []

        # Escalation path: researcher blocked, ask manager → maybe ask human
        if not findings and open_qs:
            question = open_qs[0]
            await bridge.emit("message_sent", "researcher", {
                "from_agent": "researcher", "to_agent": "manager",
                "content": f"Blocked. Question: {question}",
            })
            answer = await ask_human(bridge, "manager", "researcher", question)
            # Loop back into the same node with the human's answer
            await bridge.emit("agent_idle", "researcher", {"agent_id": "researcher"})
            return {"human_answer": answer}

        await bridge.emit("message_sent", "researcher", {
            "from_agent": "researcher", "to_agent": "manager",
            "content": f"Findings ready: {len(findings)} fact(s).",
        })
        findings_text = "\n".join(f"• {f}" for f in findings)
        await bridge.emit("task_completed", "researcher", {
            "task_id": tid, "agent_id": "researcher",
            "result": f"{len(findings)} findings:\n{findings_text}",
        })
        await bridge.emit("agent_idle", "researcher", {"agent_id": "researcher"})
        return {
            "research": {"findings": findings, "open_questions": open_qs},
            # Clear any pending human_answer so the loop edge doesn't re-fire
            "human_answer": "",
        }

    async def manager_review_research(state: GraphState) -> dict[str, Any]:
        """Manager confirms findings before passing them to the writer."""
        tid = f"review-r-{uuid.uuid4().hex[:6]}"
        await bridge.emit("task_started", "manager", {
            "task_id": tid, "agent_id": "manager", "title": "Review research",
        })
        await bridge.emit("agent_busy", "manager", {
            "agent_id": "manager", "task_id": tid,
        })

        findings = state.get("research", {}).get("findings", [])
        await bridge.emit("message_sent", "manager", {
            "from_agent": "manager",
            "content": f"Confirmed {len(findings)} findings. Handing to writer.",
        })
        await bridge.emit("delegation_requested", "manager", {
            "from_agent": "manager", "to_agent": "writer",
            "reason": "Compose summary from research",
        })
        await bridge.emit("task_completed", "manager", {
            "task_id": tid, "agent_id": "manager",
            "result": "Research approved",
        })
        await bridge.emit("agent_idle", "manager", {"agent_id": "manager"})
        return {}

    async def writer_node(state: GraphState) -> dict[str, Any]:
        """Writer composes draft OR asks manager for clarification."""
        tid = f"draft-{uuid.uuid4().hex[:6]}"
        await bridge.emit("task_created", None, {
            "task_id": tid, "title": "Write draft", "assigned_to": "writer",
        })
        await bridge.emit("task_started", "writer", {
            "task_id": tid, "agent_id": "writer", "title": "Draft",
        })
        await bridge.emit("agent_busy", "writer", {
            "agent_id": "writer", "task_id": tid,
        })

        findings = state.get("research", {}).get("findings", [])
        notes = "\n".join(f"- {f}" for f in findings)
        prompt = (
            f"Topic: {state['topic']}\n\n"
            f"Research findings:\n{notes}\n"
        )
        if state.get("human_answer"):
            prompt += f"\nManager's clarification: {state['human_answer']}"

        raw = await run("writer", prompt)
        parsed = _safe_json(raw) or {"draft": "", "questions": [raw[:120]]}
        draft = parsed.get("draft") or ""
        questions = parsed.get("questions") or []

        if not draft and questions:
            question = questions[0]
            await bridge.emit("message_sent", "writer", {
                "from_agent": "writer", "to_agent": "manager",
                "content": f"Need clarification: {question}",
            })
            answer = await ask_human(bridge, "manager", "writer", question)
            await bridge.emit("agent_idle", "writer", {"agent_id": "writer"})
            return {"human_answer": answer}

        await bridge.emit("message_sent", "writer", {
            "from_agent": "writer", "to_agent": "manager",
            "content": "Draft ready for review.",
        })
        await bridge.emit("task_completed", "writer", {
            "task_id": tid, "agent_id": "writer",
            "result": draft,
        })
        await bridge.emit("agent_idle", "writer", {"agent_id": "writer"})
        return {"draft": draft, "human_answer": ""}

    async def manager_finalize(state: GraphState) -> dict[str, Any]:
        """Manager signs off the draft and returns it to the user."""
        tid = f"final-{uuid.uuid4().hex[:6]}"
        await bridge.emit("task_started", "manager", {
            "task_id": tid, "agent_id": "manager", "title": "Finalize",
        })
        await bridge.emit("agent_busy", "manager", {
            "agent_id": "manager", "task_id": tid,
        })
        await bridge.emit("message_sent", "manager", {
            "from_agent": "manager",
            "content": "Approved. Sending final answer back to the user.",
        })
        final_draft = state.get("draft") or ""
        await bridge.emit("task_completed", "manager", {
            "task_id": tid, "agent_id": "manager",
            "result": f"Final delivered:\n{final_draft}",
        })
        await bridge.emit("agent_idle", "manager", {"agent_id": "manager"})
        return {"final": final_draft}

    return {
        "manager_scope": manager_scope,
        "researcher": researcher_node,
        "manager_review_research": manager_review_research,
        "writer": writer_node,
        "manager_finalize": manager_finalize,
    }


# ── Edge routing ───────────────────────────────────────────────


def route_after_research(state: GraphState) -> str:
    """If researcher escalated, loop back into research with the human answer."""
    if state.get("human_answer"):
        return "researcher"
    return "manager_review_research"


def route_after_writer(state: GraphState) -> str:
    """If writer escalated, loop back into writer with the human answer."""
    if state.get("human_answer"):
        return "writer"
    return "manager_finalize"


# ── Build & run ────────────────────────────────────────────────


def build_graph(bridge: OfficeBridge, llm: Any):
    nodes = make_nodes(bridge, llm)
    g: StateGraph = StateGraph(GraphState)
    g.add_node("manager_scope", nodes["manager_scope"])
    g.add_node("researcher", nodes["researcher"])
    g.add_node("manager_review_research", nodes["manager_review_research"])
    g.add_node("writer", nodes["writer"])
    g.add_node("manager_finalize", nodes["manager_finalize"])

    g.set_entry_point("manager_scope")
    g.add_edge("manager_scope", "researcher")
    g.add_conditional_edges("researcher", route_after_research, {
        "researcher": "researcher",
        "manager_review_research": "manager_review_research",
    })
    g.add_edge("manager_review_research", "writer")
    g.add_conditional_edges("writer", route_after_writer, {
        "writer": "writer",
        "manager_finalize": "manager_finalize",
    })
    g.add_edge("manager_finalize", END)
    return g.compile()


async def amain() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("topic", nargs="?",
                   default="How do CRDTs handle concurrent edits in offline-first apps?")
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--provider", choices=["deepseek", "gemini", "openai", "anthropic"])
    p.add_argument("--model")
    args = p.parse_args()

    provider = args.provider or detect_provider() or "deepseek"
    model = args.model or default_model(provider)
    print(f"[llm] provider={provider} model={model}")
    llm = build_llm(provider=args.provider, model=args.model)

    async with OfficeBridge(
        api=args.api,
        name=f"LangGraph manager · {args.topic[:40]}",
        framework="langgraph",
    ) as bridge:
        # Bring agents online (each gets their own labeled office room)
        for aid, meta in ROLES.items():
            await bridge.emit("agent_online", aid, {
                "agent_id": aid, "name": meta["name"],
                "role": meta["role"], "department": meta["department"],
            })
            await asyncio.sleep(0.2)

        graph = build_graph(bridge, llm)
        result = await graph.ainvoke({"topic": args.topic})

        print("\n══════════════════ FINAL ══════════════════")
        print(result.get("final") or "(no final draft)")
        print("═══════════════════════════════════════════")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(amain()))
