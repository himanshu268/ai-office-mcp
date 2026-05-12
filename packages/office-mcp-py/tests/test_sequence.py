"""Tests for the Sequence Number Generator."""

from __future__ import annotations

import pytest

from office_mcp.engine.sequence import SequenceGenerator


@pytest.fixture
def seq() -> SequenceGenerator:
    return SequenceGenerator()


class TestSequenceGenerator:
    async def test_starts_at_zero(self, seq: SequenceGenerator) -> None:
        result = await seq.next("s1", "a1")
        assert result == 0

    async def test_increments(self, seq: SequenceGenerator) -> None:
        r0 = await seq.next("s1", "a1")
        r1 = await seq.next("s1", "a1")
        r2 = await seq.next("s1", "a1")
        assert (r0, r1, r2) == (0, 1, 2)

    async def test_separate_per_agent(self, seq: SequenceGenerator) -> None:
        r1 = await seq.next("s1", "a1")
        r2 = await seq.next("s1", "a2")
        assert r1 == 0
        assert r2 == 0

    async def test_separate_per_session(self, seq: SequenceGenerator) -> None:
        r1 = await seq.next("s1", "a1")
        r2 = await seq.next("s2", "a1")
        assert r1 == 0
        assert r2 == 0

    async def test_reset_session(self, seq: SequenceGenerator) -> None:
        await seq.next("s1", "a1")
        await seq.next("s1", "a1")
        await seq.reset("s1")
        result = await seq.next("s1", "a1")
        assert result == 0

    async def test_reset_all(self, seq: SequenceGenerator) -> None:
        await seq.next("s1", "a1")
        await seq.next("s2", "a2")
        await seq.reset_all()
        r1 = await seq.next("s1", "a1")
        r2 = await seq.next("s2", "a2")
        assert r1 == 0
        assert r2 == 0

    async def test_current(self, seq: SequenceGenerator) -> None:
        await seq.next("s1", "a1")
        await seq.next("s1", "a1")
        current = await seq.current("s1", "a1")
        assert current == 1
