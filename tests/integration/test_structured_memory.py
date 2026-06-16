"""
Integration tests for the RedisJSON structured profile repository (Phase 5).

Requires a live Redis Stack (`docker compose up -d`). Each test uses a unique
user_id and cleans up its key.
"""

import pytest
import pytest_asyncio
from redis.asyncio import Redis

from core.exceptions import (
    AlreadyExistsError,
    ConcurrencyConflictError,
    NotFoundError,
    UserIsolationError,
    ValidationError,
)
from core.ids import new_user_id
from memory.structured.audit import InMemoryStructuredAudit
from memory.structured.repository import StructuredProfileRepository
from memory.structured.schemas import SeatPreference

pytestmark = pytest.mark.integration


@pytest.fixture
def audit() -> InMemoryStructuredAudit:
    return InMemoryStructuredAudit()


@pytest_asyncio.fixture
async def repo(redis_client: Redis, audit: InMemoryStructuredAudit) -> StructuredProfileRepository:
    return StructuredProfileRepository(redis_client, audit=audit)


@pytest_asyncio.fixture
async def user_id(redis_client: Redis) -> str:
    uid = new_user_id()
    yield uid
    await redis_client.json().delete(f"profile:{uid}")


# --- Create / read ---------------------------------------------------------
@pytest.mark.asyncio
async def test_create_and_read(repo: StructuredProfileRepository, user_id: str) -> None:
    created = await repo.create(user_id)
    assert created.user_id == user_id
    assert created.version == 1

    fetched = await repo.get(user_id)
    assert fetched is not None
    assert fetched.user_id == user_id
    assert fetched.preferred_language == "en"


@pytest.mark.asyncio
async def test_get_unknown_returns_none(repo: StructuredProfileRepository) -> None:
    assert await repo.get("usr_does_not_exist") is None


@pytest.mark.asyncio
async def test_create_twice_raises(repo: StructuredProfileRepository, user_id: str) -> None:
    await repo.create(user_id)
    with pytest.raises(AlreadyExistsError):
        await repo.create(user_id)


@pytest.mark.asyncio
async def test_get_or_create_is_idempotent(repo: StructuredProfileRepository, user_id: str) -> None:
    a = await repo.get_or_create(user_id)
    b = await repo.get_or_create(user_id)
    assert a.user_id == b.user_id
    assert b.version == 1  # second call did not create a new document


# --- Patch -----------------------------------------------------------------
@pytest.mark.asyncio
async def test_patch_one_field_increments_version(
    repo: StructuredProfileRepository, user_id: str
) -> None:
    await repo.create(user_id)
    updated = await repo.patch(
        user_id,
        updates={"travel_preferences.seat_preference": "window"},
        expected_version=1,
    )
    assert updated.version == 2
    assert updated.travel_preferences.seat_preference == SeatPreference.WINDOW


@pytest.mark.asyncio
async def test_patch_does_not_overwrite_other_fields(
    repo: StructuredProfileRepository, user_id: str
) -> None:
    """A field-level patch must leave unrelated fields intact (no full overwrite)."""
    await repo.create(user_id)
    await repo.patch(
        user_id,
        updates={"travel_preferences.seat_preference": "aisle"},
        expected_version=1,
    )
    # Change a different field; the first one must still be present.
    final = await repo.patch(
        user_id,
        updates={"preferred_language": "fr"},
        expected_version=2,
    )
    assert final.preferred_language == "fr"
    assert final.travel_preferences.seat_preference == SeatPreference.AISLE
    assert final.version == 3
    # Consent and hotel defaults are untouched.
    assert final.consent.personalization_enabled is True


@pytest.mark.asyncio
async def test_patch_nested_loyalty_program(
    repo: StructuredProfileRepository, user_id: str
) -> None:
    await repo.create(user_id)
    updated = await repo.patch(
        user_id,
        updates={"loyalty_programs.air_canada": {"member_id": "AC-123456", "verified": True}},
        expected_version=1,
    )
    assert updated.loyalty_programs["air_canada"].member_id == "AC-123456"
    assert updated.loyalty_programs["air_canada"].verified is True


@pytest.mark.asyncio
async def test_concurrent_version_conflict(repo: StructuredProfileRepository, user_id: str) -> None:
    await repo.create(user_id)
    # First writer succeeds (version 1 -> 2).
    await repo.patch(user_id, updates={"preferred_language": "es"}, expected_version=1)
    # Second writer still thinks the version is 1 -> conflict.
    with pytest.raises(ConcurrencyConflictError):
        await repo.patch(user_id, updates={"preferred_language": "de"}, expected_version=1)


@pytest.mark.asyncio
async def test_invalid_update_rejected(repo: StructuredProfileRepository, user_id: str) -> None:
    await repo.create(user_id)
    with pytest.raises(ValidationError):
        await repo.patch(
            user_id,
            updates={"travel_preferences.seat_preference": "floor"},
            expected_version=1,
        )
    # The invalid attempt must not have changed anything.
    fetched = await repo.get(user_id)
    assert fetched is not None
    assert fetched.version == 1


@pytest.mark.asyncio
async def test_patch_unknown_raises_not_found(repo: StructuredProfileRepository) -> None:
    with pytest.raises(NotFoundError):
        await repo.patch("usr_missing", updates={"preferred_language": "fr"}, expected_version=1)


# --- Isolation -------------------------------------------------------------
@pytest.mark.asyncio
async def test_cross_user_access_rejected(
    repo: StructuredProfileRepository, redis_client: Redis
) -> None:
    """A document whose stored user_id differs from the requested one is rejected."""
    user_a = new_user_id()
    user_b = new_user_id()
    try:
        a_profile = await repo.create(user_a)
        # Plant user A's document under user B's key (simulating corruption/attack).
        await redis_client.json().set(f"profile:{user_b}", "$", a_profile.model_dump(mode="json"))
        with pytest.raises(UserIsolationError):
            await repo.get(user_b)
    finally:
        await redis_client.json().delete(f"profile:{user_a}")
        await redis_client.json().delete(f"profile:{user_b}")


# --- Delete ----------------------------------------------------------------
@pytest.mark.asyncio
async def test_delete_profile(repo: StructuredProfileRepository, user_id: str) -> None:
    await repo.create(user_id)
    await repo.delete(user_id)
    assert await repo.get(user_id) is None


# --- Audit -----------------------------------------------------------------
@pytest.mark.asyncio
async def test_audit_records_create_and_patch(
    repo: StructuredProfileRepository, audit: InMemoryStructuredAudit, user_id: str
) -> None:
    await repo.create(user_id)
    await repo.patch(user_id, updates={"preferred_language": "it"}, expected_version=1)
    operations = [e.operation for e in audit.for_user(user_id)]
    assert operations == ["create", "patch"]
    patch_event = audit.for_user(user_id)[1]
    assert patch_event.before_json is not None
    assert patch_event.after_json is not None
    assert patch_event.after_json["preferred_language"] == "it"


# --- Restart recovery ------------------------------------------------------
@pytest.mark.asyncio
async def test_profile_survives_restart(repo: StructuredProfileRepository, user_id: str) -> None:
    """A fresh repository + client (simulating a process restart) sees the data."""
    await repo.create(user_id)
    await repo.patch(user_id, updates={"preferred_language": "pt"}, expected_version=1)

    fresh_client: Redis = Redis.from_url("redis://localhost:6379", decode_responses=True)
    try:
        fresh_repo = StructuredProfileRepository(fresh_client)
        restored = await fresh_repo.get(user_id)
        assert restored is not None
        assert restored.preferred_language == "pt"
        assert restored.version == 2
    finally:
        await fresh_client.aclose()
