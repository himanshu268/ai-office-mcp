"""Tests for cooperative pause checkpoints + force-pause exception."""

from __future__ import annotations

import asyncio

import pytest

from office_mcp.engine.pause import PauseChecker, PauseRequested


async def test_no_pause_returns_immediately() -> None:
    p = PauseChecker()
    # Not paused — should return without blocking
    await asyncio.wait_for(p.check("s1"), timeout=0.5)


async def test_local_flag_blocks_until_resume() -> None:
    p = PauseChecker(poll_interval=0.05)
    p.set_local_flag("s1", True)

    task = asyncio.create_task(p.check("s1", agent_id="a1"))
    await asyncio.sleep(0.1)
    assert not task.done()

    # Resume
    p.set_local_flag("s1", False)
    p.signal_resume("s1")
    await asyncio.wait_for(task, timeout=1.0)


async def test_force_pause_raises() -> None:
    p = PauseChecker()
    p.set_local_flag("s1", True)
    p.enable_force("s1")

    with pytest.raises(PauseRequested):
        await p.check("s1", "a1")


async def test_disable_force_falls_back_to_cooperative() -> None:
    p = PauseChecker(poll_interval=0.05)
    p.set_local_flag("s1", True)
    p.enable_force("s1")
    p.disable_force("s1")

    task = asyncio.create_task(p.check("s1"))
    await asyncio.sleep(0.1)
    assert not task.done()  # No exception raised — cooperative wait

    p.set_local_flag("s1", False)
    p.signal_resume("s1")
    await asyncio.wait_for(task, timeout=1.0)


async def test_redis_flag_getter_used_when_set() -> None:
    p = PauseChecker(poll_interval=0.05)
    state = {"paused": True}

    async def getter(_sid: str) -> bool:
        return state["paused"]

    p.set_flag_getter(getter)

    task = asyncio.create_task(p.check("s1"))
    await asyncio.sleep(0.1)
    assert not task.done()

    state["paused"] = False
    p.signal_resume("s1")
    await asyncio.wait_for(task, timeout=1.0)
