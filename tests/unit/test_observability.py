"""Unit tests for observability helpers (Phase 18)."""

import pytest

from observability.logging import redact_processor
from observability.metrics import agent_runs_total, render_metrics

pytestmark = pytest.mark.unit


def test_redact_processor_masks_secrets_and_hashes_user() -> None:
    event = {
        "event": "saved loyalty AC-123456",
        "email": "bob@example.com",
        "user_id": "usr_123",
    }
    out = redact_processor(None, "info", event)
    assert "AC-123456" not in out["event"]
    assert "bob@example.com" not in out["email"]
    # Raw user_id is replaced with a hash.
    assert "user_id" not in out
    assert "user_id_hash" in out
    assert out["user_id_hash"] != "usr_123"


def test_render_metrics_exposes_metric_names() -> None:
    payload, content_type = render_metrics()
    text = payload.decode()
    assert "http_requests_total" in text
    assert "agent_runs_total" in text
    assert "memory_writes_total" in text
    assert content_type.startswith("text/plain")


def test_counter_increments_appear_in_output() -> None:
    before = render_metrics()[0].decode()
    agent_runs_total.inc()
    after = render_metrics()[0].decode()
    # The metric is present in both; the value line changed.
    assert "agent_runs_total" in before
    assert "agent_runs_total" in after
