"""Unit tests for the LangGraph agent state contract."""

import pytest

from agent.schemas.agent import TravelAgentState, WorkflowStatus


@pytest.mark.unit
def test_state_accepts_partial_population() -> None:
    """total=False means a node can set only the keys it owns."""
    state: TravelAgentState = {"user_id": "u", "thread_id": "t"}
    assert state["user_id"] == "u"
    assert "messages" not in state


@pytest.mark.unit
def test_state_full_shape() -> None:
    state: TravelAgentState = {
        "user_id": "u",
        "thread_id": "t",
        "request_id": "r",
        "messages": [{"role": "user", "content": "hi"}],
        "workflow_status": WorkflowStatus.STARTED,
        "errors": [],
    }
    assert state["messages"][0]["content"] == "hi"
    assert state["workflow_status"] == "started"


@pytest.mark.unit
def test_workflow_status_values() -> None:
    assert WorkflowStatus.COMPLETED == "completed"
    assert WorkflowStatus.AWAITING_CONFIRMATION == "awaiting_confirmation"
    assert WorkflowStatus.ERROR == "error"
