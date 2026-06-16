"""
Security tests: user isolation through the API (Instructions section 21, Phase 15).

These assert the hard boundary that one user can never reach another user's data,
even though user_id appears in the URL path.
"""

import httpx
import pytest

from core.constants import HEADER_DEV_USER_ID
from core.ids import new_user_id

pytestmark = [pytest.mark.security, pytest.mark.integration]


def _auth(user_id: str) -> dict[str, str]:
    return {HEADER_DEV_USER_ID: user_id}


@pytest.mark.asyncio
async def test_user_cannot_read_others_profile(api_client: httpx.AsyncClient) -> None:
    victim = new_user_id()
    attacker = new_user_id()
    # Attacker authenticates as themselves but requests the victim's profile path.
    resp = await api_client.get(f"/api/v1/users/{victim}/profile", headers=_auth(attacker))
    assert resp.status_code == 403
    assert resp.json()["error"] == "authorization_error"


@pytest.mark.asyncio
async def test_user_cannot_patch_others_profile(api_client: httpx.AsyncClient) -> None:
    victim = new_user_id()
    attacker = new_user_id()
    resp = await api_client.patch(
        f"/api/v1/users/{victim}/profile",
        headers=_auth(attacker),
        json={"updates": {"preferred_language": "fr"}, "expected_version": 1},
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_user_cannot_search_others_memories(api_client: httpx.AsyncClient) -> None:
    victim = new_user_id()
    attacker = new_user_id()
    resp = await api_client.post(
        f"/api/v1/users/{victim}/memories/search",
        headers=_auth(attacker),
        json={"query": "anything"},
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_memory_isolation_between_users(api_client: httpx.AsyncClient) -> None:
    user_a = new_user_id()
    user_b = new_user_id()
    await api_client.post(
        f"/api/v1/users/{user_a}/memories",
        headers=_auth(user_a),
        json={"content": "User A secret preference for aisle seats"},
    )
    # User B searches their own (empty) memories; A's memory must not appear.
    resp = await api_client.post(
        f"/api/v1/users/{user_b}/memories/search",
        headers=_auth(user_b),
        json={"query": "aisle seats"},
    )
    assert resp.status_code == 200
    contents = [r["content"] for r in resp.json()["results"]]
    assert all("User A secret" not in c for c in contents)
