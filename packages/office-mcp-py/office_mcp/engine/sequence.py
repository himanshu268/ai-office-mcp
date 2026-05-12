"""Sequence number generator — monotonic per (session_id, agent_id)."""

from __future__ import annotations

import asyncio
from collections import defaultdict


class SequenceGenerator:
    """Thread-safe monotonic sequence number generator.

    Each (session_id, agent_id) pair gets its own counter.
    Sequence numbers start at 0 and increment by 1.
    """

    def __init__(self) -> None:
        self._counters: dict[tuple[str, str], int] = defaultdict(int)
        self._lock = asyncio.Lock()

    async def next(self, session_id: str, agent_id: str) -> int:
        """Return the next sequence number for a (session, agent) pair."""
        key = (session_id, agent_id)
        async with self._lock:
            seq = self._counters[key]
            self._counters[key] = seq + 1
            return seq

    async def current(self, session_id: str, agent_id: str) -> int:
        """Return the current (last assigned) sequence number without incrementing."""
        key = (session_id, agent_id)
        async with self._lock:
            return max(0, self._counters.get(key, 0) - 1)

    async def reset(self, session_id: str) -> None:
        """Reset all counters for a session."""
        async with self._lock:
            keys_to_remove = [k for k in self._counters if k[0] == session_id]
            for k in keys_to_remove:
                del self._counters[k]

    async def reset_all(self) -> None:
        """Reset all counters."""
        async with self._lock:
            self._counters.clear()
