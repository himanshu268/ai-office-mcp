# AutoGen Quickstart

Stream Microsoft AutoGen multi-agent conversations into the AI Office.

## Prerequisites

- Python 3.12+
- A running AI Office MCP backend (`make dev`)
- One or more `ConversableAgent` instances

## Install

```bash
pip install office-mcp[autogen]
```

## Attach the adapter

```python
from autogen import ConversableAgent, GroupChat, GroupChatManager
from office_mcp.adapters.autogen import AutoGenAdapter
from office_mcp.engine.event_bus import EventBus

alice = ConversableAgent(name="Alice", system_message="...")
bob   = ConversableAgent(name="Bob",   system_message="...")

bus = EventBus()
await bus.start()
adapter = AutoGenAdapter(bus, session_id="autogen-demo")
await adapter.attach([alice, bob])

# Or wrap a GroupChatManager to capture speaker selection
manager = GroupChatManager(groupchat=GroupChat(agents=[alice, bob], messages=[]))
await adapter.attach([manager, alice, bob])

# Run your conversation
alice.initiate_chat(bob, message="Hi Bob, ...")

await adapter.detach()
await bus.stop()
```

## What gets emitted

| AutoGen hook | MCP event |
|---|---|
| `register_reply` (per agent) | `message_sent` between agents |
| `process_message_before_send` | `tool_called` when message contains tool calls |
| `GroupChatManager` reply | `delegation_requested` (speaker selection) |
| Detach | `agent_offline` for every agent |

## HITL pause

The `process_message_before_send` hook is a synchronous boundary, so the adapter calls `check_pause_sync` to block conversation turns. Pausing a session freezes message dispatch until you resume.

## Notes

- AutoGen lacks a clean way to remove `register_reply`/`register_hook`. `detach()` clears adapter references but does not unregister upstream hooks. Reusing the same agents in multiple sessions can lead to duplicate emissions.
