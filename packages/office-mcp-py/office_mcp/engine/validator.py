"""Event validation against shared JSON Schemas."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema

# Path to shared schemas relative to this file
_SCHEMA_ROOT = Path(__file__).resolve().parents[3] / "office-mcp-shared" / "schemas"

# All known event types and their schema definition locations
EVENT_TYPE_SCHEMA_MAP: dict[str, tuple[str, str]] = {
    # Agent lifecycle
    "agent_online": ("events/agent-lifecycle.json", "agent_online"),
    "agent_offline": ("events/agent-lifecycle.json", "agent_offline"),
    "agent_busy": ("events/agent-lifecycle.json", "agent_busy"),
    "agent_idle": ("events/agent-lifecycle.json", "agent_idle"),
    # Tasks
    "task_created": ("events/task.json", "task_created"),
    "task_started": ("events/task.json", "task_started"),
    "task_completed": ("events/task.json", "task_completed"),
    "task_failed": ("events/task.json", "task_failed"),
    # Communication
    "message_sent": ("events/communication.json", "message_sent"),
    "delegation_requested": ("events/communication.json", "delegation_requested"),
    "delegation_accepted": ("events/communication.json", "delegation_accepted"),
    # Tool
    "tool_called": ("events/tool.json", "tool_called"),
    "tool_completed": ("events/tool.json", "tool_completed"),
    "tool_failed": ("events/tool.json", "tool_failed"),
    # Memory
    "memory_read": ("events/memory.json", "memory_read"),
    "memory_write": ("events/memory.json", "memory_write"),
    # Session
    "session_started": ("events/session.json", "session_started"),
    "session_paused": ("events/session.json", "session_paused"),
    "session_resumed": ("events/session.json", "session_resumed"),
    "session_completed": ("events/session.json", "session_completed"),
    # System
    "approval_requested": ("events/system.json", "approval_requested"),
    "approval_resolved": ("events/system.json", "approval_resolved"),
    "instruction_injected": ("events/system.json", "instruction_injected"),
    "backpressure_drop": ("events/system.json", "backpressure_drop"),
    "adapter_error": ("events/system.json", "adapter_error"),
}

# Lifecycle/task events that must NEVER be dropped under backpressure
UNDROPABLE_EVENT_TYPES: frozenset[str] = frozenset({
    "agent_online", "agent_offline",
    "task_created", "task_started", "task_completed", "task_failed",
    "session_started", "session_paused", "session_resumed", "session_completed",
    "approval_requested", "approval_resolved", "instruction_injected",
})

# Events safe to drop under extreme backpressure (lowest priority first)
DROPABLE_EVENT_TYPES: list[str] = [
    "memory_read", "memory_write",
    "tool_called", "tool_completed", "tool_failed",
    "message_sent",
]


def _load_schema(path: str) -> dict[str, Any]:
    """Load a JSON Schema file."""
    full_path = _SCHEMA_ROOT / path
    with open(full_path) as f:
        return json.load(f)  # type: ignore[no-any-return]


# Cache loaded schemas
_schema_cache: dict[str, dict[str, Any]] = {}


def _get_schema(path: str) -> dict[str, Any]:
    """Get a schema from cache or load it."""
    if path not in _schema_cache:
        _schema_cache[path] = _load_schema(path)
    return _schema_cache[path]


def validate_envelope(event: dict[str, Any]) -> list[str]:
    """Validate an event against the envelope schema. Returns list of errors."""
    envelope_schema = _get_schema("event-envelope.json")
    validator = jsonschema.Draft202012Validator(envelope_schema)
    return [e.message for e in validator.iter_errors(event)]


def validate_payload(event_type: str, payload: dict[str, Any]) -> list[str]:
    """Validate event payload against its type-specific schema. Returns list of errors."""
    if event_type not in EVENT_TYPE_SCHEMA_MAP:
        return [f"Unknown event type: {event_type}"]

    schema_file, definition_name = EVENT_TYPE_SCHEMA_MAP[event_type]
    schema_doc = _get_schema(schema_file)

    if "definitions" not in schema_doc or definition_name not in schema_doc["definitions"]:
        return [f"Schema definition not found: {definition_name} in {schema_file}"]

    payload_schema = schema_doc["definitions"][definition_name]
    validator = jsonschema.Draft202012Validator(payload_schema)
    return [e.message for e in validator.iter_errors(payload)]


def validate_event(event: dict[str, Any]) -> list[str]:
    """Full validation: envelope + payload. Returns list of errors (empty = valid)."""
    errors = validate_envelope(event)
    if errors:
        return errors

    event_type = event.get("event_type", "")
    payload = event.get("payload", {})
    errors.extend(validate_payload(event_type, payload))
    return errors


def get_all_event_types() -> list[str]:
    """Return all known event type names."""
    return list(EVENT_TYPE_SCHEMA_MAP.keys())
