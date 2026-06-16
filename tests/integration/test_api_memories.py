"""Integration tests for profile, memory, consent API (Phase 15). Requires Redis + PG."""

import httpx
import pytest

from core.constants import HEADER_DEV_USER_ID
from core.ids import new_user_id

pytestmark = pytest.mark.integration


def _auth(user_id: str) -> dict[str, str]:
    return {HEADER_DEV_USER_ID: user_id}


@pytest.mark.asyncio
async def test_get_profile_creates_default(api_client: httpx.AsyncClient) -> None:
    user = new_user_id()
    resp = await api_client.get(f"/api/v1/users/{user}/profile", headers=_auth(user))
    assert resp.status_code == 200
    body = resp.json()
    assert body["user_id"] == user
    assert body["version"] == 1


@pytest.mark.asyncio
async def test_patch_profile(api_client: httpx.AsyncClient) -> None:
    user = new_user_id()
    await api_client.get(f"/api/v1/users/{user}/profile", headers=_auth(user))
    resp = await api_client.patch(
        f"/api/v1/users/{user}/profile",
        headers=_auth(user),
        json={"updates": {"preferred_language": "fr"}, "expected_version": 1},
    )
    assert resp.status_code == 200
    assert resp.json()["preferred_language"] == "fr"
    assert resp.json()["version"] == 2


@pytest.mark.asyncio
async def test_create_and_search_memory(api_client: httpx.AsyncClient) -> None:
    user = new_user_id()
    created = await api_client.post(
        f"/api/v1/users/{user}/memories",
        headers=_auth(user),
        json={"content": "User prefers quiet hotels near transit"},
    )
    assert created.status_code == 201

    search = await api_client.post(
        f"/api/v1/users/{user}/memories/search",
        headers=_auth(user),
        json={"query": "quiet hotel near transit", "k": 5},
    )
    assert search.status_code == 200
    results = search.json()["results"]
    assert any("quiet hotels" in r["content"] for r in results)


@pytest.mark.asyncio
async def test_consent_set_and_get(api_client: httpx.AsyncClient) -> None:
    user = new_user_id()
    await api_client.post(
        f"/api/v1/users/{user}/consent",
        headers=_auth(user),
        json={"consent_type": "long_term_memory", "granted": True},
    )
    resp = await api_client.get(f"/api/v1/users/{user}/consent", headers=_auth(user))
    assert resp.status_code == 200
    assert resp.json()["consent"]["long_term_memory"] is True


@pytest.mark.asyncio
async def test_trip_search(api_client: httpx.AsyncClient) -> None:
    user = new_user_id()
    resp = await api_client.post(
        "/api/v1/trips/search",
        headers=_auth(user),
        json={"origin": "YYZ", "destination": "FCO", "departure_date": "2026-09-10"},
    )
    assert resp.status_code == 200
    assert len(resp.json()["options"]) == 3
