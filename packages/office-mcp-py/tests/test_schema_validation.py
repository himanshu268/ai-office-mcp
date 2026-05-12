"""Contract tests — validate all event types against shared JSON schemas."""

from __future__ import annotations

import uuid

import pytest

from office_mcp.engine.validator import (
    get_all_event_types,
    validate_envelope,
    validate_event,
    validate_payload,
)

SESSION_ID = str(uuid.uuid4())

# Sample payloads for every event type
SAMPLE_PAYLOADS: dict[str, dict] = {
    "agent_online": {"agent_id": "a1", "name": "Agent One", "role": "Researcher", "department": "Research"},
    "agent_offline": {"agent_id": "a1", "reason": "Session ended"},
    "agent_busy": {"agent_id": "a1", "task_id": "t1"},
    "agent_idle": {"agent_id": "a1", "previous_task_id": "t1"},
    "task_created": {"task_id": "t1", "title": "Research papers", "assigned_to": "a1"},
    "task_started": {"task_id": "t1", "agent_id": "a1"},
    "task_completed": {"task_id": "t1", "agent_id": "a1", "result": "Done"},
    "task_failed": {"task_id": "t1", "agent_id": "a1", "error": "Timeout"},
    "message_sent": {"from_agent": "a1", "to_agent": "a2", "content": "Hello"},
    "delegation_requested": {"from_agent": "a1", "to_agent": "a2", "reason": "Need help"},
    "delegation_accepted": {"agent_id": "a2", "task_id": "t1"},
    "tool_called": {"agent_id": "a1", "tool_name": "web_search", "tool_input": {"q": "AI"}},
    "tool_completed": {"agent_id": "a1", "tool_name": "web_search", "output": "results", "duration_ms": 100},
    "tool_failed": {"agent_id": "a1", "tool_name": "web_search", "error": "Timeout"},
    "memory_read": {"agent_id": "a1", "query": "AI safety"},
    "memory_write": {"agent_id": "a1", "content": "New finding"},
    "session_started": {"session_id": SESSION_ID, "framework": "custom", "name": "Test"},
    "session_paused": {"session_id": SESSION_ID, "reason": "User pause"},
    "session_resumed": {"session_id": SESSION_ID},
    "session_completed": {"session_id": SESSION_ID, "total_events": 42},
    "approval_requested": {"agent_id": "a1", "action": "Deploy to production"},
    "approval_resolved": {"task_id": "t1", "decision": "approved"},
    "instruction_injected": {"agent_id": "a1", "message": "Focus on edge cases"},
    "backpressure_drop": {"count": 5, "event_types_dropped": ["memory_read"]},
    "adapter_error": {"error": "Connection failed", "adapter": "crewai"},
}


class TestSchemaValidation:
    """Ensure all event types validate against their schemas."""

    @pytest.mark.parametrize("event_type", get_all_event_types())
    def test_payload_validates(self, event_type: str) -> None:
        """Each event type's sample payload must pass validation."""
        payload = SAMPLE_PAYLOADS[event_type]
        errors = validate_payload(event_type, payload)
        assert errors == [], f"{event_type} payload failed: {errors}"

    @pytest.mark.parametrize("event_type", get_all_event_types())
    def test_full_event_validates(self, event_type: str) -> None:
        """A complete event envelope+payload must pass validation."""
        event = {
            "event_id": str(uuid.uuid4()),
            "session_id": SESSION_ID,
            "agent_id": "a1",
            "event_type": event_type,
            "sequence_number": 0,
            "timestamp": "2026-05-09T12:00:00Z",
            "payload": SAMPLE_PAYLOADS[event_type],
            "metadata": {},
        }
        errors = validate_event(event)
        assert errors == [], f"{event_type} full event failed: {errors}"

    def test_envelope_rejects_missing_fields(self) -> None:
        errors = validate_envelope({"event_type": "agent_online"})
        assert len(errors) > 0

    def test_unknown_event_type(self) -> None:
        errors = validate_payload("nonexistent_event", {})
        assert any("Unknown" in e for e in errors)

    def test_all_event_types_have_samples(self) -> None:
        """Every known event type must have a sample payload for testing."""
        for et in get_all_event_types():
            assert et in SAMPLE_PAYLOADS, f"Missing sample for {et}"
