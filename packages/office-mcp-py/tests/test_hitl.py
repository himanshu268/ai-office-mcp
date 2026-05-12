"""Tests for HITL engine — approval gate, instruction injector."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from office_mcp.engine.hitl import ApprovalGate, InstructionInjector, HITLEngine


class TestApprovalGate:
    """Tests for ApprovalGate."""

    async def test_request_and_resolve(self) -> None:
        gate = ApprovalGate()

        # Start approval request in background
        async def request():
            return await gate.request_approval(
                session_id="s1",
                agent_id="a1",
                action="Deploy to production",
                timeout=5.0,
            )

        task = asyncio.create_task(request())

        # Allow event loop to process
        await asyncio.sleep(0.1)

        # Should have 1 pending
        pending = gate.get_pending("s1")
        assert len(pending) == 1
        assert pending[0].action == "Deploy to production"
        assert pending[0].status == "pending"

        # Resolve it
        result = gate.resolve(pending[0].id, "approved", resolved_by="tester")
        assert result is not None
        assert result.status == "approved"

        # Request should complete
        completed = await task
        assert completed.decision == "approved"
        assert completed.resolved_by == "tester"

        # No more pending
        assert gate.pending_count == 0

    async def test_reject_approval(self) -> None:
        gate = ApprovalGate()

        task = asyncio.create_task(
            gate.request_approval(
                session_id="s1", agent_id="a1",
                action="Delete database", timeout=5.0,
            )
        )
        await asyncio.sleep(0.1)

        pending = gate.get_pending()
        gate.resolve(pending[0].id, "rejected")
        result = await task
        assert result.status == "rejected"

    async def test_modify_approval(self) -> None:
        gate = ApprovalGate()

        task = asyncio.create_task(
            gate.request_approval(
                session_id="s1", agent_id="a1",
                action="Send email to all users", timeout=5.0,
            )
        )
        await asyncio.sleep(0.1)

        pending = gate.get_pending()
        gate.resolve(pending[0].id, "modified", modified_action="Send email to admins only")
        result = await task
        assert result.status == "modified"
        assert result.modified_action == "Send email to admins only"

    async def test_timeout(self) -> None:
        gate = ApprovalGate()

        result = await gate.request_approval(
            session_id="s1", agent_id="a1",
            action="Test", timeout=0.1,
        )
        assert result.status == "timeout"

    async def test_resolve_nonexistent(self) -> None:
        gate = ApprovalGate()
        result = gate.resolve("nonexistent", "approved")
        assert result is None

    async def test_callback_fired(self) -> None:
        gate = ApprovalGate()
        received: list[Any] = []

        async def on_approval(req: Any) -> None:
            received.append(req)

        gate.on_approval(on_approval)

        task = asyncio.create_task(
            gate.request_approval(
                session_id="s1", agent_id="a1",
                action="Test callback", timeout=5.0,
            )
        )
        await asyncio.sleep(0.1)

        assert len(received) == 1
        assert received[0].action == "Test callback"

        # Cleanup
        pending = gate.get_pending()
        gate.resolve(pending[0].id, "approved")
        await task

    async def test_filter_by_session(self) -> None:
        gate = ApprovalGate()

        t1 = asyncio.create_task(
            gate.request_approval(session_id="s1", agent_id="a1", action="A1", timeout=5.0)
        )
        t2 = asyncio.create_task(
            gate.request_approval(session_id="s2", agent_id="a2", action="A2", timeout=5.0)
        )
        await asyncio.sleep(0.1)

        assert len(gate.get_pending("s1")) == 1
        assert len(gate.get_pending("s2")) == 1
        assert len(gate.get_pending()) == 2

        # Cleanup
        for p in gate.get_pending():
            gate.resolve(p.id, "approved")
        await t1
        await t2


class TestInstructionInjector:
    """Tests for InstructionInjector."""

    async def test_inject_and_poll(self) -> None:
        injector = InstructionInjector()

        result = await injector.inject(
            session_id="s1", agent_id="a1",
            message="Focus on edge cases",
        )
        assert result["message"] == "Focus on edge cases"
        assert result["agent_id"] == "a1"

        # Poll should return the instruction
        instruction = await injector.poll("s1", "a1")
        assert instruction is not None
        assert instruction["message"] == "Focus on edge cases"

        # Poll again — should be empty
        instruction = await injector.poll("s1", "a1")
        assert instruction is None

    async def test_multiple_injections(self) -> None:
        injector = InstructionInjector()

        await injector.inject(session_id="s1", agent_id="a1", message="First")
        await injector.inject(session_id="s1", agent_id="a1", message="Second")

        # Should get in order
        i1 = await injector.poll("s1", "a1")
        i2 = await injector.poll("s1", "a1")
        assert i1 is not None and i1["message"] == "First"
        assert i2 is not None and i2["message"] == "Second"

    async def test_per_agent_isolation(self) -> None:
        injector = InstructionInjector()

        await injector.inject(session_id="s1", agent_id="a1", message="For A1")
        await injector.inject(session_id="s1", agent_id="a2", message="For A2")

        # Each agent gets their own instruction
        i1 = await injector.poll("s1", "a1")
        i2 = await injector.poll("s1", "a2")
        assert i1 is not None and i1["message"] == "For A1"
        assert i2 is not None and i2["message"] == "For A2"

    async def test_history(self) -> None:
        injector = InstructionInjector()

        await injector.inject(session_id="s1", agent_id="a1", message="First")
        await injector.inject(session_id="s2", agent_id="a2", message="Second")

        history = injector.get_history()
        assert len(history) == 2

        # Filter by session
        s1_history = injector.get_history("s1")
        assert len(s1_history) == 1
        assert s1_history[0]["message"] == "First"

    async def test_poll_empty(self) -> None:
        injector = InstructionInjector()
        result = await injector.poll("s1", "nonexistent")
        assert result is None


class TestHITLEngine:
    """Tests for the combined HITLEngine."""

    async def test_combined_workflow(self) -> None:
        engine = HITLEngine()

        # Inject instruction
        instruction = await engine.inject_instruction(
            session_id="s1", agent_id="a1",
            message="Be careful with PII data",
        )
        assert instruction is not None

        # Poll for it
        polled = await engine.poll_instructions("s1", "a1")
        assert polled is not None
        assert polled["message"] == "Be careful with PII data"

        # Request approval
        task = asyncio.create_task(
            engine.request_approval(
                session_id="s1", agent_id="a1",
                action="Share data externally", timeout=5.0,
            )
        )
        await asyncio.sleep(0.1)

        pending = engine.approvals.get_pending()
        assert len(pending) == 1

        # Resolve
        engine.resolve_approval(approval_id=pending[0].id, decision="approved")
        result = await task
        assert result.decision == "approved"
