"""Tests verifying GenericAdapter respects cooperative pause checkpoints."""

from __future__ import annotations

import asyncio

import pytest

from office_mcp.adapters.generic import GenericAdapter
from office_mcp.engine.event_bus import EventBus
from office_mcp.engine.pause import PauseChecker, PauseRequested


@pytest.fixture
async def bus() -> EventBus:
    b = EventBus()
    await b.start()
    yield b  # type: ignore[misc]
    await b.stop()


async def test_generic_emit_blocks_when_paused(bus: EventBus) -> None:
    pause = PauseChecker(poll_interval=0.05)
    adapter = GenericAdapter(bus, session_id="s1", pause_checker=pause)
    await adapter.attach()
    pause.set_local_flag("s1", True)

    task = asyncio.create_task(adapter.emit({
        "event_type": "agent_online",
        "agent_id": "a1",
        "payload": {"agent_id": "a1", "name": "A1"},
    }))

    await asyncio.sleep(0.15)
    assert not task.done(), "emit should block while session paused"

    pause.set_local_flag("s1", False)
    pause.signal_resume("s1")
    result = await asyncio.wait_for(task, timeout=1.0)
    assert result is not None


async def test_generic_emit_force_pause_raises(bus: EventBus) -> None:
    pause = PauseChecker()
    adapter = GenericAdapter(bus, session_id="s1", pause_checker=pause)
    await adapter.attach()
    pause.set_local_flag("s1", True)
    pause.enable_force("s1")

    with pytest.raises(PauseRequested):
        await adapter.emit({
            "event_type": "agent_online",
            "agent_id": "a1",
            "payload": {"agent_id": "a1", "name": "A1"},
        })
