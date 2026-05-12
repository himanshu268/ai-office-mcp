"""LangChain manager-orchestrated workflow with tool-based delegation.

Idiomatic LangChain pattern: ONE agent (the manager) loops with tools that
*are* the other agents. Each tool wraps a sub-agent's chain — when the
manager calls it, the sub-agent runs and returns its result. The manager
also has an `escalate_to_human` tool for HITL.

Topology:

                  ┌───────────┐
                  │   USER    │
                  └─────┬─────┘
                        ▼
                  ┌───────────────┐
                  │   MANAGER     │  (LangChain AgentExecutor)
                  └─┬─┬─┬─────────┘
                    │ │ │
                    │ │ └─► escalate_to_human(q)  ─► HITL approval
                    │ └────► hire_writer(brief)    ─► Writer chain
                    └──────► hire_researcher(q)    ─► Researcher chain

Run:
    pip install -r requirements.txt
    export DEEPSEEK_API_KEY=sk-...        # or GOOGLE_API_KEY, OPENAI_API_KEY, ...
    python main.py "Why does Postgres MVCC need vacuum?"
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from langchain.agents import AgentExecutor, create_tool_calling_agent  # noqa: E402
from langchain_core.prompts import ChatPromptTemplate                  # noqa: E402
from langchain_core.tools import tool                                   # noqa: E402

from llm import build_llm, detect_provider, default_model              # noqa: E402
from office_bridge import OfficeBridge                                  # noqa: E402


# ── Roles ──────────────────────────────────────────────────────


ROLES = {
    "manager": {
        "name": "Maya Manager",
        "role": "Project Manager",
        "department": "Management",
    },
    "researcher": {
        "name": "Riku Researcher",
        "role": "Researcher",
        "department": "Research",
    },
    "writer": {
        "name": "Wren Writer",
        "role": "Content Writer",
        "department": "Marketing",
    },
}


# ── Globals so the @tool functions can reach the bridge + LLM ──


_BRIDGE: OfficeBridge | None = None
_LLM: Any = None
_LOOP: asyncio.AbstractEventLoop | None = None


def _run(coro: Any) -> Any:
    """Tool callbacks are sync; bridge to the running asyncio loop."""
    assert _LOOP is not None
    if _LOOP.is_running():
        return asyncio.run_coroutine_threadsafe(coro, _LOOP).result(timeout=600)
    return _LOOP.run_until_complete(coro)


async def _llm_call(agent_id: str, system: str, user: str) -> str:
    """Call the LLM with bracketing tool_called/tool_completed events."""
    assert _BRIDGE is not None
    inv = uuid.uuid4().hex[:8]
    await _BRIDGE.emit("tool_called", agent_id, {
        "agent_id": agent_id, "tool_name": "llm_chat",
        "tool_input": {"prompt": user[:120]}, "invocation_id": inv,
    })
    from langchain_core.messages import HumanMessage, SystemMessage
    resp = await _LLM.ainvoke([SystemMessage(content=system), HumanMessage(content=user)])
    text = (resp.content if hasattr(resp, "content") else str(resp)).strip()
    await _BRIDGE.emit("tool_completed", agent_id, {
        "agent_id": agent_id, "tool_name": "llm_chat",
        "output": text[:200],
    })
    return text


# ── Sub-agent tools the manager can call ──────────────────────


@tool("hire_researcher")
def hire_researcher(question: str) -> str:
    """Send a research question to the Researcher and get back 3-5 findings.

    Use this when you need concrete factual material on a topic. Pass the
    most specific question you can — vague briefs come back vague.
    """
    async def _run_research() -> str:
        bridge = _BRIDGE
        assert bridge is not None
        tid = f"r-{uuid.uuid4().hex[:6]}"
        await bridge.emit("delegation_requested", "manager", {
            "from_agent": "manager", "to_agent": "researcher",
            "reason": question[:120],
        })
        await bridge.emit("task_created", None, {
            "task_id": tid, "title": "Research", "assigned_to": "researcher",
        })
        await bridge.emit("task_started", "researcher", {
            "task_id": tid, "agent_id": "researcher", "title": question[:60],
        })
        await bridge.emit("agent_busy", "researcher", {
            "agent_id": "researcher", "task_id": tid,
        })

        system = (
            "You are a domain researcher. Given a question, return 3-5 "
            "concrete factual findings as a bulleted list. Be direct."
        )
        text = await _llm_call("researcher", system, question)

        await bridge.emit("message_sent", "researcher", {
            "from_agent": "researcher", "to_agent": "manager",
            "content": "Findings ready.",
        })
        await bridge.emit("task_completed", "researcher", {
            "task_id": tid, "agent_id": "researcher", "result": text[:120],
        })
        await bridge.emit("agent_idle", "researcher", {"agent_id": "researcher"})
        return text

    return _run(_run_research())


@tool("hire_writer")
def hire_writer(brief: str) -> str:
    """Send a brief + research notes to the Writer and get back a draft.

    `brief` should include the topic and the research findings. The writer
    returns a 5-7 sentence prose summary.
    """
    async def _run_writer() -> str:
        bridge = _BRIDGE
        assert bridge is not None
        tid = f"w-{uuid.uuid4().hex[:6]}"
        await bridge.emit("delegation_requested", "manager", {
            "from_agent": "manager", "to_agent": "writer",
            "reason": "Compose draft from findings",
        })
        await bridge.emit("task_created", None, {
            "task_id": tid, "title": "Draft", "assigned_to": "writer",
        })
        await bridge.emit("task_started", "writer", {
            "task_id": tid, "agent_id": "writer", "title": "Draft",
        })
        await bridge.emit("agent_busy", "writer", {
            "agent_id": "writer", "task_id": tid,
        })

        system = (
            "You are a technical writer. Given a brief and research notes, "
            "write a tight 5-7 sentence prose summary. No bullets, no fluff."
        )
        text = await _llm_call("writer", system, brief)

        await bridge.emit("message_sent", "writer", {
            "from_agent": "writer", "to_agent": "manager",
            "content": "Draft ready.",
        })
        await bridge.emit("task_completed", "writer", {
            "task_id": tid, "agent_id": "writer", "result": text[:120],
        })
        await bridge.emit("agent_idle", "writer", {"agent_id": "writer"})
        return text

    return _run(_run_writer())


@tool("escalate_to_human")
def escalate_to_human(question: str) -> str:
    """Ask the human operator a question the team cannot answer.

    Use ONLY when truly blocked. Provide a concise question; the human's
    answer comes back as a string.
    """
    async def _ask() -> str:
        bridge = _BRIDGE
        assert bridge is not None
        await bridge.emit("approval_requested", "manager", {
            "approval_id": f"esc-{uuid.uuid4().hex[:6]}",
            "agent_id": "manager",
            "action": f"Manager blocked. Question: {question}",
            "context": {"question": question},
        })
        print(f"\n[HITL] Manager → human: {question}")
        answer = input("Your answer (Enter to skip): ").strip() or "use your best judgment"
        await bridge.emit("approval_resolved", "manager", {
            "decision": "modified",
            "modified_action": answer,
            "resolved_by": "human",
        })
        return answer

    return _run(_ask())


# ── Manager AgentExecutor ─────────────────────────────────────


def build_manager(llm: Any) -> AgentExecutor:
    prompt = ChatPromptTemplate.from_messages([
        ("system",
         "You are Maya, a project manager running a small team. "
         "Given a user topic, you must:\n"
         "  1. Call hire_researcher with a specific question to gather findings.\n"
         "  2. Call hire_writer with a brief that combines the topic + findings.\n"
         "  3. Return the writer's draft to the user.\n"
         "Use escalate_to_human ONLY if the team is genuinely blocked. "
         "Be efficient — at most one researcher call and one writer call "
         "per topic unless something is clearly wrong."),
        ("user", "{topic}"),
        ("placeholder", "{agent_scratchpad}"),
    ])

    tools = [hire_researcher, hire_writer, escalate_to_human]
    agent = create_tool_calling_agent(llm, tools, prompt)
    return AgentExecutor(
        agent=agent, tools=tools, verbose=True, max_iterations=8,
    )


# ── Run ───────────────────────────────────────────────────────


async def amain() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("topic", nargs="?",
                   default="Why does Postgres MVCC need vacuum?")
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--provider", choices=["deepseek", "gemini", "openai", "anthropic"])
    p.add_argument("--model")
    args = p.parse_args()

    provider = args.provider or detect_provider() or "deepseek"
    model = args.model or default_model(provider)
    print(f"[llm] provider={provider} model={model}")

    global _LLM, _BRIDGE, _LOOP
    _LLM = build_llm(provider=args.provider, model=args.model)
    _LOOP = asyncio.get_running_loop()

    async with OfficeBridge(
        api=args.api,
        name=f"LangChain manager · {args.topic[:40]}",
        framework="langchain",
    ) as bridge:
        _BRIDGE = bridge

        for aid, meta in ROLES.items():
            await bridge.emit("agent_online", aid, {
                "agent_id": aid, "name": meta["name"],
                "role": meta["role"], "department": meta["department"],
            })
            await asyncio.sleep(0.2)

        # Manager top-level task
        mtid = f"m-{uuid.uuid4().hex[:6]}"
        await bridge.emit("task_created", None, {
            "task_id": mtid, "title": "Deliver answer to user",
            "assigned_to": "manager",
        })
        await bridge.emit("task_started", "manager", {
            "task_id": mtid, "agent_id": "manager",
            "title": args.topic[:60],
        })
        await bridge.emit("agent_busy", "manager", {
            "agent_id": "manager", "task_id": mtid,
        })

        executor = build_manager(_LLM)
        try:
            result = await executor.ainvoke({"topic": args.topic})
            output = result.get("output") or str(result)
        except Exception as e:
            await bridge.emit("task_failed", "manager", {
                "task_id": mtid, "agent_id": "manager",
                "error": str(e), "error_type": type(e).__name__,
            })
            raise

        await bridge.emit("message_sent", "manager", {
            "from_agent": "manager", "content": "Final answer ready.",
        })
        await bridge.emit("task_completed", "manager", {
            "task_id": mtid, "agent_id": "manager",
            "result": output[:120] if isinstance(output, str) else "Done",
        })
        await bridge.emit("agent_idle", "manager", {"agent_id": "manager"})

        print("\n══════════════════ FINAL ══════════════════")
        print(output)
        print("═══════════════════════════════════════════")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(amain()))
