"""LangGraph Adapter — wraps CompiledGraph with an ObservedGraph proxy.

Usage:
    from office_mcp.adapters.langgraph import LangGraphAdapter

    adapter = LangGraphAdapter(event_bus)
    observed = await adapter.attach(compiled_graph)
    result = await observed.ainvoke(input_data)

Integration points (no monkey-patching):
    - graph.astream(input, stream_mode="updates") yields per-node updates
    - ObservedGraph proxy replaces invoke/ainvoke
    - BaseCallbackHandler captures tool calls inside nodes
    - Conditional edges detected by comparing against graph definition
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from office_mcp.adapters.base import BaseAdapter
from office_mcp.engine.event_bus import EventBus

logger = logging.getLogger(__name__)


class ObservedGraph:
    """Proxy wrapper around a LangGraph CompiledGraph.

    Replaces invoke() and ainvoke() with instrumented versions
    that consume astream internally and emit MCP events.
    """

    def __init__(self, graph: Any, adapter: LangGraphAdapter) -> None:
        self._graph = graph
        self._adapter = adapter
        self._node_names: set[str] = set()

        # Extract node names from graph definition
        try:
            if hasattr(graph, "nodes"):
                self._node_names = set(graph.nodes.keys())
        except Exception:
            logger.debug("Could not extract node names from graph")

    async def ainvoke(self, input_data: Any, config: dict[str, Any] | None = None, **kwargs: Any) -> Any:
        """Instrumented async invoke — streams internally and emits events."""
        last_state: dict[str, Any] = {}
        final_result: Any = None
        prev_node: str | None = None

        try:
            async for update in self._graph.astream(
                input_data, config=config, stream_mode="updates", **kwargs
            ):
                for node_name, node_output in update.items():
                    # Emit node_entered
                    await self._adapter._emit_node_entered(node_name)

                    # Emit edge_traversed if we have a previous node
                    if prev_node is not None:
                        conditional = self._is_conditional_edge(prev_node, node_name)
                        await self._adapter._emit_edge_traversed(prev_node, node_name, conditional)

                    # Capture state diff
                    state_diff = self._compute_state_diff(last_state, node_output)

                    # Emit node_exited
                    await self._adapter._emit_node_exited(node_name, state_diff)

                    if isinstance(node_output, dict):
                        last_state.update(node_output)
                    final_result = node_output
                    prev_node = node_name

        except Exception as exc:
            await self._adapter.safe_emit(self._adapter._make_event(
                "task_failed", None,
                {"task_id": "graph_execution", "agent_id": "langgraph", "error": str(exc)},
            ))
            raise

        return final_result

    def invoke(self, input_data: Any, config: dict[str, Any] | None = None, **kwargs: Any) -> Any:
        """Synchronous invoke — delegates to ainvoke via asyncio."""
        import asyncio
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # We're inside an async context — can't use run_until_complete
                # Fall back to non-instrumented invoke
                logger.warning("Sync invoke called from async context — using non-instrumented path")
                return self._graph.invoke(input_data, config=config, **kwargs)
            return loop.run_until_complete(self.ainvoke(input_data, config=config, **kwargs))
        except RuntimeError:
            return asyncio.run(self.ainvoke(input_data, config=config, **kwargs))

    def _is_conditional_edge(self, from_node: str, to_node: str) -> bool:
        """Detect if an edge is conditional by checking graph definition."""
        try:
            if hasattr(self._graph, "builder") and hasattr(self._graph.builder, "_conditional_edges"):
                conditional_sources = set(self._graph.builder._conditional_edges.keys())
                return from_node in conditional_sources
        except Exception:
            pass
        return False

    def _compute_state_diff(self, old_state: dict[str, Any], new_output: Any) -> dict[str, Any]:
        """Compute a simple diff between states."""
        if not isinstance(new_output, dict):
            return {"output": str(new_output)[:500]}

        diff: dict[str, Any] = {}
        for key, value in new_output.items():
            if key not in old_state or old_state[key] != value:
                diff[key] = str(value)[:200]
        return diff

    def __getattr__(self, name: str) -> Any:
        """Proxy all other attributes to the wrapped graph."""
        return getattr(self._graph, name)


class LangGraphAdapter(BaseAdapter):
    """Adapter for LangGraph framework.

    Wraps a CompiledGraph in an ObservedGraph proxy that emits
    MCP events for node entries, exits, and edge traversals.
    """

    def __init__(self, event_bus: EventBus, session_id: str | None = None) -> None:
        super().__init__(event_bus, session_id)
        self._observed_graph: ObservedGraph | None = None
        self._node_agent_map: dict[str, str] = {}  # node_name → agent_id

    @property
    def adapter_name(self) -> str:
        return "langgraph"

    @property
    def framework_name(self) -> str:
        return "langgraph"

    async def attach(self, graph: Any) -> ObservedGraph:
        """Attach to a LangGraph CompiledGraph.

        Returns an ObservedGraph proxy that emits MCP events.
        Use the returned object instead of the original graph.
        """
        self._observed_graph = ObservedGraph(graph, self)

        # Map graph nodes to agent IDs
        try:
            if hasattr(graph, "nodes"):
                for node_name in graph.nodes:
                    agent_id = f"node-{node_name}"
                    self._node_agent_map[node_name] = agent_id
                    await self.safe_emit(self._make_event(
                        "agent_online", agent_id,
                        {"agent_id": agent_id, "name": node_name, "role": "Graph Node", "department": "LangGraph"},
                    ))
        except Exception:
            logger.debug("Could not map graph nodes to agents")

        self._attached = True
        logger.info("LangGraph adapter attached with %d nodes", len(self._node_agent_map))
        return self._observed_graph

    async def detach(self) -> None:
        """Detach the adapter."""
        # Emit agent_offline for all nodes
        for node_name, agent_id in self._node_agent_map.items():
            await self.safe_emit(self._make_event(
                "agent_offline", agent_id,
                {"agent_id": agent_id, "reason": "Graph detached"},
            ))
        self._node_agent_map.clear()
        self._observed_graph = None
        self._attached = False
        logger.info("LangGraph adapter detached")

    async def _emit_node_entered(self, node_name: str) -> None:
        """Emit events when a graph node begins execution."""
        agent_id = self._node_agent_map.get(node_name, f"node-{node_name}")
        # Cooperative pause checkpoint — between node executions
        await self.check_pause(agent_id)
        await self.safe_emit(self._make_event(
            "task_started", agent_id,
            {"task_id": f"node-{node_name}", "agent_id": agent_id, "title": f"Executing node: {node_name}"},
        ))
        await self.safe_emit(self._make_event(
            "agent_busy", agent_id,
            {"agent_id": agent_id, "task_id": f"node-{node_name}"},
        ))

    async def _emit_node_exited(self, node_name: str, state_diff: dict[str, Any]) -> None:
        """Emit events when a graph node finishes execution."""
        agent_id = self._node_agent_map.get(node_name, f"node-{node_name}")
        await self.safe_emit(self._make_event(
            "task_completed", agent_id,
            {"task_id": f"node-{node_name}", "agent_id": agent_id, "result": str(state_diff)[:500]},
            metadata={"state_diff": state_diff},
        ))
        await self.safe_emit(self._make_event(
            "agent_idle", agent_id,
            {"agent_id": agent_id, "previous_task_id": f"node-{node_name}"},
        ))

    async def _emit_edge_traversed(self, from_node: str, to_node: str, conditional: bool) -> None:
        """Emit delegation event representing an edge traversal."""
        from_agent = self._node_agent_map.get(from_node, f"node-{from_node}")
        to_agent = self._node_agent_map.get(to_node, f"node-{to_node}")
        await self.safe_emit(self._make_event(
            "delegation_requested", from_agent,
            {"from_agent": from_agent, "to_agent": to_agent, "reason": f"Edge: {from_node} → {to_node}"},
            metadata={"conditional": conditional, "from_node": from_node, "to_node": to_node},
        ))
