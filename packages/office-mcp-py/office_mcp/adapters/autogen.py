"""AutoGen Adapter — hooks into ConversableAgent via register_reply/register_hook.

Usage:
    from office_mcp.adapters.autogen import AutoGenAdapter

    adapter = AutoGenAdapter(event_bus)
    await adapter.attach(agents=[agent_a, agent_b])
    # Run your AutoGen conversation
    await adapter.detach()

Integration points (no monkey-patching):
    - register_reply hook       → message_sent before dispatch
    - process_message_before_send → tool_called / tool_completed detection
    - GroupChatManager speaker selection → delegation_requested
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from office_mcp.adapters.base import BaseAdapter
from office_mcp.engine.event_bus import EventBus

logger = logging.getLogger(__name__)


class AutoGenAdapter(BaseAdapter):
    """Adapter for Microsoft AutoGen conversational multi-agent framework.

    Walks the agent list and registers reply/message hooks on each
    ConversableAgent to capture conversation events.
    """

    def __init__(self, event_bus: EventBus, session_id: str | None = None) -> None:
        super().__init__(event_bus, session_id)
        self._agent_map: dict[int, str] = {}  # id(agent) → agent_id
        self._agents: list[Any] = []
        self._hooks_installed: bool = False
        self._loop: Any = None

    @property
    def adapter_name(self) -> str:
        return "autogen"

    @property
    def framework_name(self) -> str:
        return "autogen"

    async def attach(self, agents: list[Any] | Any = None, **kwargs: Any) -> None:
        """Attach to AutoGen agents.

        Args:
            agents: A list of ConversableAgent instances, or a single agent.
        """
        if agents is None:
            agents = kwargs.get("target", [])

        if not isinstance(agents, list):
            agents = [agents]

        import asyncio
        try:
            self._loop = asyncio.get_event_loop()
        except RuntimeError:
            self._loop = None

        self._agents = agents

        for i, agent in enumerate(agents):
            agent_name = getattr(agent, "name", f"agent-{i}")
            agent_id = agent_name.lower().replace(" ", "-")
            self._agent_map[id(agent)] = agent_id

            # Emit agent_online
            await self.safe_emit(self._make_event(
                "agent_online", agent_id,
                {
                    "agent_id": agent_id,
                    "name": agent_name,
                    "role": getattr(agent, "description", None) or getattr(agent, "system_message", "Agent")[:50],
                },
            ))

            # Register hooks
            self._install_hooks(agent)

        self._hooks_installed = True
        self._attached = True
        logger.info("AutoGen adapter attached to %d agents", len(self._agent_map))

    def _install_hooks(self, agent: Any) -> None:
        """Install reply and message hooks on a single agent."""
        agent_id = self._agent_map.get(id(agent), "unknown")
        adapter = self  # Capture for closures

        # ── Reply hook: fires before agent sends a reply ──────
        try:
            if hasattr(agent, "register_reply"):
                def reply_hook(
                    recipient: Any,
                    messages: list[dict[str, Any]] | None,
                    sender: Any,
                    config: Any,
                    **kw: Any,
                ) -> tuple[bool, Any]:
                    """Hook that fires before agent generates a reply."""
                    try:
                        sender_id = adapter._agent_map.get(id(sender), "unknown")
                        recipient_id = adapter._agent_map.get(id(recipient), agent_id)

                        # Get the last message content
                        content = ""
                        if messages:
                            last_msg = messages[-1]
                            content = last_msg.get("content", "") if isinstance(last_msg, dict) else str(last_msg)

                        if content:
                            import asyncio
                            try:
                                loop = asyncio.get_event_loop()
                                if loop.is_running():
                                    asyncio.run_coroutine_threadsafe(
                                        adapter.safe_emit(adapter._make_event(
                                            "message_sent", sender_id,
                                            {"from_agent": sender_id, "to_agent": recipient_id, "content": str(content)[:500]},
                                        )),
                                        loop,
                                    )
                            except RuntimeError:
                                pass
                    except Exception:
                        logger.debug("Reply hook error", exc_info=True)

                    return False, None  # Don't intercept, let normal flow continue

                agent.register_reply(
                    [type(a) for a in self._agents],
                    reply_hook,
                    position=0,
                )
        except Exception:
            logger.debug("Could not register reply hook on %s", agent_id)

        # ── Message hook: detect tool calls ───────────────────
        try:
            if hasattr(agent, "register_hook"):
                def message_hook(message: dict[str, Any]) -> dict[str, Any]:
                    """Hook that fires before message is sent."""
                    # Cooperative pause checkpoint — between conversation turns
                    try:
                        adapter.check_pause_sync(agent_id, loop=adapter._loop)
                    except Exception:
                        logger.debug("Pause check error", exc_info=True)
                    try:
                        # Detect tool calls in the message
                        tool_calls = message.get("tool_calls", [])
                        if tool_calls:
                            import asyncio
                            for tc in tool_calls:
                                func = tc.get("function", {})
                                tool_name = func.get("name", "unknown")

                                try:
                                    loop = asyncio.get_event_loop()
                                    if loop.is_running():
                                        asyncio.run_coroutine_threadsafe(
                                            adapter.safe_emit(adapter._make_event(
                                                "tool_called", agent_id,
                                                {"agent_id": agent_id, "tool_name": tool_name, "tool_input": {}},
                                            )),
                                            loop,
                                        )
                                except RuntimeError:
                                    pass
                    except Exception:
                        logger.debug("Message hook error", exc_info=True)

                    return message  # Pass through unchanged

                agent.register_hook(
                    hookable_method="process_message_before_send",
                    hook=message_hook,
                )
        except Exception:
            logger.debug("Could not register message hook on %s", agent_id)

        # ── Group chat: detect speaker selection ──────────────
        try:
            # Check if this is a GroupChatManager
            group_chat_manager_type = None
            try:
                from autogen import GroupChatManager
                group_chat_manager_type = GroupChatManager
            except ImportError:
                pass

            if group_chat_manager_type and isinstance(agent, group_chat_manager_type):
                if hasattr(agent, "register_reply"):
                    def group_chat_hook(
                        recipient: Any, messages: Any, sender: Any, config: Any, **kw: Any,
                    ) -> tuple[bool, Any]:
                        try:
                            import asyncio
                            selected = getattr(agent, "_last_speaker", None)
                            if selected:
                                selected_id = adapter._agent_map.get(id(selected), "unknown")
                                sender_id = adapter._agent_map.get(id(sender), "unknown")
                                try:
                                    loop = asyncio.get_event_loop()
                                    if loop.is_running():
                                        asyncio.run_coroutine_threadsafe(
                                            adapter.safe_emit(adapter._make_event(
                                                "delegation_requested", sender_id,
                                                {
                                                    "from_agent": sender_id,
                                                    "to_agent": selected_id,
                                                    "reason": "Group chat speaker selection",
                                                },
                                                metadata={"selection_method": "group_chat"},
                                            )),
                                            loop,
                                        )
                                except RuntimeError:
                                    pass
                        except Exception:
                            logger.debug("Group chat hook error", exc_info=True)
                        return False, None

                    agent.register_reply(
                        [type(a) for a in self._agents],
                        group_chat_hook,
                        position=0,
                    )
        except Exception:
            logger.debug("Could not register group chat hook on %s", agent_id)

    async def detach(self) -> None:
        """Detach the adapter and emit agent_offline for all agents."""
        for agent_obj_id, agent_id in self._agent_map.items():
            await self.safe_emit(self._make_event(
                "agent_offline", agent_id,
                {"agent_id": agent_id, "reason": "Adapter detached"},
            ))

        self._agent_map.clear()
        self._agents.clear()
        self._hooks_installed = False
        self._attached = False
        logger.info("AutoGen adapter detached")
