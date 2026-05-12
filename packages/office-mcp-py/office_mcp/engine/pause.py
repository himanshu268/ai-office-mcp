"""Cooperative pause/resume — checked at adapter framework checkpoints.

Two modes:
- Cooperative (default): adapters check `is_paused()` at safe checkpoints
  (between tasks/turns/nodes) and block until resumed.
- Force (opt-in per session): `office.pause(force=True)` raises
  `PauseRequested` from inside the adapter to abort current step.
  Disabled by default — interacts badly with framework retry logic.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)


class PauseRequested(Exception):
    """Raised in force-pause mode to abort current adapter step."""


# Async getter callable returning current pause state for a session
PauseFlagGetter = Callable[[str], Awaitable[bool]]


class PauseChecker:
    """In-process pause checker with cooperative blocking + force mode.

    Wraps a Redis pause-flag getter (or any async bool source) with
    a polling loop and per-session asyncio Events for resume signals.
    """

    def __init__(
        self,
        flag_getter: PauseFlagGetter | None = None,
        poll_interval: float = 0.25,
    ) -> None:
        self._flag_getter = flag_getter
        self._poll_interval = poll_interval
        self._local_flags: dict[str, bool] = {}
        self._force_sessions: set[str] = set()
        self._resume_events: dict[str, asyncio.Event] = {}

    def set_flag_getter(self, getter: PauseFlagGetter) -> None:
        """Wire the Redis-backed flag getter after deps init."""
        self._flag_getter = getter

    def enable_force(self, session_id: str) -> None:
        """Opt-in force pause for a session."""
        self._force_sessions.add(session_id)

    def disable_force(self, session_id: str) -> None:
        self._force_sessions.discard(session_id)

    def is_force_enabled(self, session_id: str) -> bool:
        return session_id in self._force_sessions

    def set_local_flag(self, session_id: str, paused: bool) -> None:
        """Set in-memory pause flag (used when Redis unavailable)."""
        self._local_flags[session_id] = paused
        if not paused:
            ev = self._resume_events.get(session_id)
            if ev:
                ev.set()
                ev.clear()

    async def is_paused(self, session_id: str) -> bool:
        """Check if a session is currently paused."""
        if self._flag_getter is not None:
            try:
                return await self._flag_getter(session_id)
            except Exception:
                logger.exception("Pause flag getter failed for %s", session_id)
        return self._local_flags.get(session_id, False)

    async def check(self, session_id: str, agent_id: str | None = None) -> None:
        """Cooperative checkpoint — block while session is paused.

        Adapters call this at safe boundaries:
        - CrewAI: between tasks, between agent turns
        - LangGraph: between node executions
        - AutoGen: between conversation turns
        - Generic: in `emit()`

        Raises:
            PauseRequested: if force-pause is enabled for this session.
        """
        if not await self.is_paused(session_id):
            return

        if session_id in self._force_sessions:
            raise PauseRequested(
                f"Force pause requested for session {session_id}"
            )

        # Cooperative wait
        logger.info(
            "Adapter pausing at checkpoint (session=%s, agent=%s)",
            session_id, agent_id,
        )
        ev = self._resume_events.setdefault(session_id, asyncio.Event())
        while await self.is_paused(session_id):
            try:
                await asyncio.wait_for(ev.wait(), timeout=self._poll_interval)
            except asyncio.TimeoutError:
                continue
            ev.clear()

    def signal_resume(self, session_id: str) -> None:
        """Wake any adapters blocked at a cooperative checkpoint."""
        ev = self._resume_events.get(session_id)
        if ev:
            ev.set()


_singleton: PauseChecker | None = None


def get_pause_checker() -> PauseChecker:
    """Return the process-wide PauseChecker."""
    global _singleton
    if _singleton is None:
        _singleton = PauseChecker()
    return _singleton


def set_pause_checker(checker: PauseChecker) -> None:
    """Override the singleton (mainly for tests)."""
    global _singleton
    _singleton = checker
