"""CrewAI manager-orchestrated workflow.

A 3-agent crew run with CrewAI's hierarchical Process. The Manager owns
delegation; the Researcher and Writer execute concrete tasks. Manager can
delegate to crew members (CrewAI's built-in `Delegate work to coworker`
tool surfaces as `delegation_requested` in the office UI).

If a sub-agent blocks, manager escalates via `ask_human` — surfaces an
`approval_requested` event in the office and pauses on stdin.

Topology:
                    ┌────────────┐
                    │   USER     │
                    └─────┬──────┘
                          ▼
                    ┌────────────┐
                    │  MANAGER   │ ◄──── HITL escalation if stuck
                    └─┬──────────┘
                      │ delegates
              ┌───────┴────────┐
              ▼                ▼
        ┌───────────┐    ┌───────────┐
        │ RESEARCH  │    │  WRITER   │
        └───────────┘    └───────────┘

Run:
    pip install -r requirements.txt
    export DEEPSEEK_API_KEY=sk-...        # or GOOGLE_API_KEY, OPENAI_API_KEY, ...
    python main.py "What is the difference between WAL and rollback journals?"
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from llm import build_llm, detect_provider, default_model    # noqa: E402
from office_bridge import OfficeBridge                       # noqa: E402

from crewai import Agent, Crew, Process, Task                # noqa: E402
from crewai.tools import tool                                # noqa: E402

from office_mcp.adapters.crewai import CrewAIAdapter         # noqa: E402


# ── HITL escalation tool exposed to the manager ────────────────


_BRIDGE: OfficeBridge | None = None


@tool("escalate_to_human")
def escalate_to_human(question: str) -> str:
    """Ask the human operator a question the crew cannot answer.

    Use this only when the team is genuinely blocked. Provide a concise
    question; the human's answer is returned as a string.
    """
    bridge = _BRIDGE
    if bridge is None:
        return "no human available — use your best judgment"

    async def _emit_request() -> str:
        approval_id = f"esc-{uuid.uuid4().hex[:6]}"
        await bridge.emit("approval_requested", "manager", {
            "approval_id": approval_id, "agent_id": "manager",
            "action": f"Crew blocked. Question: {question}",
            "context": {"question": question},
        })
        print(f"\n[HITL] Crew → human: {question}")
        answer = input("Your answer (Enter to skip): ").strip() or "use your best judgment"
        await bridge.emit("approval_resolved", "manager", {
            "decision": "modified",
            "modified_action": answer,
            "resolved_by": "human",
        })
        return answer

    # We're in a sync tool callback; bridge to the running loop
    loop = asyncio.get_event_loop()
    if loop.is_running():
        fut = asyncio.run_coroutine_threadsafe(_emit_request(), loop)
        return fut.result(timeout=600)
    return loop.run_until_complete(_emit_request())


# ── Crew construction ─────────────────────────────────────────


def build_crew(llm: Any, manager_llm: Any) -> Crew:
    """Three agents + two tasks under a hierarchical manager."""

    researcher = Agent(
        role="Researcher",
        goal=(
            "Provide concrete, factual research on the topic the manager hands "
            "you. Return 3-5 specific findings; flag what you can't verify."
        ),
        backstory=(
            "You are a meticulous domain researcher. You distinguish facts from "
            "claims, name your sources, and never invent statistics."
        ),
        llm=llm,
        allow_delegation=False,
        verbose=True,
    )

    writer = Agent(
        role="Content Writer",
        goal=(
            "Turn research findings into a clean, tight 5-7 sentence summary "
            "for a technical audience."
        ),
        backstory=(
            "You write clear, no-fluff technical explanations. You structure "
            "ideas before sentences, and you prefer concrete examples over "
            "abstract claims."
        ),
        llm=llm,
        allow_delegation=False,
        verbose=True,
    )

    manager = Agent(
        role="Project Manager",
        goal=(
            "Deliver a final answer to the user. You scope the work, delegate "
            "to the researcher, review the findings, hand them to the writer, "
            "review the draft, and ship. Use escalate_to_human ONLY when the "
            "crew is truly blocked."
        ),
        backstory=(
            "You are an experienced project manager. You break ambiguous user "
            "requests into concrete sub-tasks, delegate, and review work."
        ),
        llm=manager_llm,
        allow_delegation=True,
        tools=[escalate_to_human],
        verbose=True,
    )

    research_task = Task(
        description=(
            "Research the user's topic: {topic}.\n"
            "Return 3-5 concrete findings as a bulleted list."
        ),
        expected_output="A bulleted list of 3-5 specific factual findings.",
        agent=researcher,
    )

    write_task = Task(
        description=(
            "Using the research findings, write a tight 5-7 sentence summary "
            "for a technical reader. No bullet lists. No fluff."
        ),
        expected_output="A 5-7 sentence prose summary.",
        agent=writer,
        context=[research_task],
    )

    return Crew(
        agents=[researcher, writer],
        tasks=[research_task, write_task],
        manager_agent=manager,
        process=Process.hierarchical,
        verbose=True,
    )


# ── Run ───────────────────────────────────────────────────────


async def amain() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("topic", nargs="?",
                   default="What is the difference between WAL and rollback journals?")
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--provider", choices=["deepseek", "gemini", "openai", "anthropic"])
    p.add_argument("--model")
    args = p.parse_args()

    provider = args.provider or detect_provider() or "deepseek"
    model = args.model or default_model(provider)
    print(f"[llm] provider={provider} model={model}")
    llm = build_llm(provider=args.provider, model=args.model)
    # Manager and worker can use different LLMs; here we keep them the same.
    manager_llm = build_llm(provider=args.provider, model=args.model, temperature=0.3)

    global _BRIDGE
    async with OfficeBridge(
        api=args.api,
        name=f"CrewAI manager · {args.topic[:40]}",
        framework="crewai",
    ) as bridge:
        _BRIDGE = bridge

        # Bring the three crew members online so they get rooms in the UI.
        for aid, meta in {
            "manager":    {"name": "Maya Manager",   "role": "Project Manager", "department": "Management"},
            "researcher": {"name": "Riku Researcher","role": "Researcher",      "department": "Research"},
            "writer":     {"name": "Wren Writer",    "role": "Content Writer",  "department": "Marketing"},
        }.items():
            await bridge.emit("agent_online", aid, {
                "agent_id": aid, "name": meta["name"],
                "role": meta["role"], "department": meta["department"],
            })

        crew = build_crew(llm, manager_llm)

        # Attach the CrewAI adapter so framework events stream into the office
        adapter = CrewAIAdapter(bridge.bus, session_id=bridge.session_id)
        await adapter.attach(crew)

        try:
            # CrewAI's kickoff is synchronous; run it in a thread so the
            # asyncio loop (and bridge HTTP forwarding) keep moving.
            result = await asyncio.to_thread(
                crew.kickoff, inputs={"topic": args.topic},
            )
        finally:
            await adapter.detach()

        print("\n══════════════════ FINAL ══════════════════")
        print(getattr(result, "raw", result))
        print("═══════════════════════════════════════════")
    return 0


if __name__ == "__main__":
    # CrewAI's default OPENAI_API_KEY check shouts if unset; suppress.
    os.environ.setdefault("OPENAI_API_KEY", "unused-by-deepseek-or-gemini")
    sys.exit(asyncio.run(amain()))
