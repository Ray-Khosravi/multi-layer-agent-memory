"""Integration tests for conversation + health API (Phase 15). Requires Redis + PG."""

import httpx
import pytest

from core.constants import HEADER_DEV_USER_ID, HEADER_IDEMPOTENCY_KEY
from core.ids import new_user_id

pytestmark = pytest.mark.integration


def _auth(user_id: str) -> dict[str, str]:
    return {HEADER_DEV_USER_ID: user_id}


@pytest.mark.asyncio
async def test_health_live(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.get("/health/live")
    assert resp.status_code == 200
    assert resp.json()["status"] == "alive"


@pytest.mark.asyncio
async def test_health_ready(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.get("/health/ready")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ready"


@pytest.mark.asyncio
async def test_create_conversation_and_message(api_client: httpx.AsyncClient) -> None:
    user = new_user_id()
    created = await api_client.post("/api/v1/conversations", headers=_auth(user))
    assert created.status_code == 200
    thread_id = created.json()["thread_id"]

    msg = await api_client.post(
        f"/api/v1/conversations/{thread_id}/messages",
        headers=_auth(user),
        json={"content": "Plan a trip to Rome"},
    )
    assert msg.status_code == 200
    assert msg.json()["response"]


@pytest.mark.asyncio
async def test_message_includes_memory_snapshot(api_client: httpx.AsyncClient) -> None:
    """The message response exposes the per-turn memory pipeline the UI renders."""
    user = new_user_id()
    created = await api_client.post("/api/v1/conversations", headers=_auth(user))
    thread_id = created.json()["thread_id"]
    msg = await api_client.post(
        f"/api/v1/conversations/{thread_id}/messages",
        headers=_auth(user),
        json={"content": "Plan a trip from Paris to Tokyo"},
    )
    assert msg.status_code == 200
    mem = msg.json()["memory"]
    # Every memory layer must be represented for the visualizer.
    assert mem["short_term"]["message_count"] >= 2
    assert "structured_profile" in mem
    assert "retrieved" in mem["long_term"]
    assert mem["classification"]["intent"] == "travel_planning"
    assert mem["classification"]["origin"] == "Paris"
    assert mem["classification"]["destination"] == "Tokyo"
    assert "decisions" in mem


@pytest.mark.asyncio
async def test_storage_inspector_shows_real_persistence(api_client: httpx.AsyncClient) -> None:
    """The storage endpoint reads back what was actually persisted, per user."""
    user = new_user_id()
    created = await api_client.post("/api/v1/conversations", headers=_auth(user))
    thread_id = created.json()["thread_id"]
    await api_client.post(
        f"/api/v1/conversations/{thread_id}/messages",
        headers=_auth(user),
        json={"content": "I always prefer vegetarian meals."},
    )

    resp = await api_client.get("/api/v1/system/storage", headers=_auth(user))
    assert resp.status_code == 200
    data = resp.json()
    # A free-form preference was written to long-term Redis and is read back here.
    assert data["counts"]["long_term"] >= 1
    assert any("vegetarian" in m["content"] for m in data["long_term_redis"])
    assert data["long_term_redis"][0]["source_thread_id"] == thread_id
    # PostgreSQL audit trail recorded the activity.
    assert data["counts"]["audit"] >= 1

    # Isolation: a different user sees none of it.
    other = await api_client.get("/api/v1/system/storage", headers=_auth(new_user_id()))
    assert other.json()["counts"]["long_term"] == 0


@pytest.mark.asyncio
async def test_reset_wipes_user_memory(api_client: httpx.AsyncClient) -> None:
    """Reset clears the user's persisted memory back to a clean slate."""
    user = new_user_id()
    created = await api_client.post("/api/v1/conversations", headers=_auth(user))
    thread_id = created.json()["thread_id"]
    # A directive seat (structured) + a free-form preference (long-term).
    await api_client.post(
        f"/api/v1/conversations/{thread_id}/messages",
        headers=_auth(user),
        json={"content": "From now on, always give me a window seat."},
    )
    await api_client.post(
        f"/api/v1/conversations/{thread_id}/messages",
        headers=_auth(user),
        json={"content": "I always prefer vegetarian meals."},
    )
    before = (await api_client.get("/api/v1/system/storage", headers=_auth(user))).json()
    assert before["counts"]["long_term"] >= 1
    assert before["structured_redis"] is not None

    reset = await api_client.post("/api/v1/system/reset", headers=_auth(user))
    assert reset.status_code == 200
    assert reset.json()["reset"] is True

    after = (await api_client.get("/api/v1/system/storage", headers=_auth(user))).json()
    assert after["counts"]["long_term"] == 0
    assert after["counts"]["audit"] == 0
    assert after["structured_redis"] is None


@pytest.mark.asyncio
async def test_system_info_exposes_providers_without_secrets(
    api_client: httpx.AsyncClient,
) -> None:
    resp = await api_client.get("/api/v1/system/info", headers=_auth(new_user_id()))
    assert resp.status_code == 200
    info = resp.json()
    assert {"provider", "model", "real"} <= info["llm"].keys()
    assert {"provider", "model", "dimension", "real"} <= info["embedding"].keys()
    # No secret material may ever appear in this payload.
    blob = resp.text.lower()
    assert "api_key" not in blob and "sk-ant" not in blob and "password" not in blob


@pytest.mark.asyncio
async def test_missing_identity_is_unauthorized(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.post("/api/v1/conversations")
    assert resp.status_code == 401
    assert resp.json()["error"] == "authentication_error"


@pytest.mark.asyncio
async def test_message_validation_error(api_client: httpx.AsyncClient) -> None:
    user = new_user_id()
    created = await api_client.post("/api/v1/conversations", headers=_auth(user))
    thread_id = created.json()["thread_id"]
    resp = await api_client.post(
        f"/api/v1/conversations/{thread_id}/messages",
        headers=_auth(user),
        json={"content": ""},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_thread_ownership_enforced(api_client: httpx.AsyncClient) -> None:
    owner = new_user_id()
    attacker = new_user_id()
    created = await api_client.post("/api/v1/conversations", headers=_auth(owner))
    thread_id = created.json()["thread_id"]
    await api_client.post(
        f"/api/v1/conversations/{thread_id}/messages",
        headers=_auth(owner),
        json={"content": "hi"},
    )
    # Attacker tries to read the owner's thread.
    resp = await api_client.get(f"/api/v1/conversations/{thread_id}", headers=_auth(attacker))
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_idempotent_message(api_client: httpx.AsyncClient) -> None:
    user = new_user_id()
    created = await api_client.post("/api/v1/conversations", headers=_auth(user))
    thread_id = created.json()["thread_id"]
    headers = {**_auth(user), HEADER_IDEMPOTENCY_KEY: "idem-msg-1"}

    first = await api_client.post(
        f"/api/v1/conversations/{thread_id}/messages",
        headers=headers,
        json={"content": "I prefer aisle seats"},
    )
    second = await api_client.post(
        f"/api/v1/conversations/{thread_id}/messages",
        headers=headers,
        json={"content": "I prefer aisle seats"},
    )
    assert first.status_code == 200
    assert first.json() == second.json()  # same stored response, no repeat


@pytest.mark.asyncio
async def test_get_unknown_conversation_404(api_client: httpx.AsyncClient) -> None:
    user = new_user_id()
    resp = await api_client.get("/api/v1/conversations/thr_does_not_exist", headers=_auth(user))
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_dependency_unavailable_returns_503() -> None:
    """An app with no initialized context reports the dependency as unavailable."""
    from apps.api.main import create_app

    app = create_app(context=None)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health/ready", headers=_auth("u"))
    assert resp.status_code == 503
