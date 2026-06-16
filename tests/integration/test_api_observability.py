"""Integration test for the metrics endpoint (Phase 18). Requires Redis + PG."""

import httpx
import pytest

from core.constants import HEADER_DEV_USER_ID
from core.ids import new_user_id

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_metrics_endpoint_and_request_counter(api_client: httpx.AsyncClient) -> None:
    # Make a request so the middleware records it.
    await api_client.get("/health/live")
    resp = await api_client.get("/metrics")
    assert resp.status_code == 200
    body = resp.text
    assert "http_requests_total" in body
    # The /health/live call was counted.
    assert 'path="/health/live"' in body


@pytest.mark.asyncio
async def test_agent_run_metric_increments(api_client: httpx.AsyncClient) -> None:
    user = new_user_id()
    created = await api_client.post("/api/v1/conversations", headers={HEADER_DEV_USER_ID: user})
    thread_id = created.json()["thread_id"]
    await api_client.post(
        f"/api/v1/conversations/{thread_id}/messages",
        headers={HEADER_DEV_USER_ID: user},
        json={"content": "Plan a trip"},
    )
    metrics = (await api_client.get("/metrics")).text
    assert "agent_runs_total" in metrics
