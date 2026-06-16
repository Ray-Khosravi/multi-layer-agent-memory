"""
Structured profile repository backed by RedisJSON (Instructions section 7.3, Phase 5).

Responsibilities:
  * create / read a user's structured profile (one RedisJSON document per user)
  * apply validated partial updates without rewriting the whole document
  * enforce optimistic concurrency via a version field (see versioning.py)
  * enforce user isolation: a profile is only ever reached by its own user_id,
    and a defensive check rejects a document whose user_id does not match
  * emit an audit event for every create / patch / delete

The key is derived from the trusted user_id, so one user can never address
another user's document.
"""

from typing import Any

from pydantic import ValidationError as PydanticValidationError
from redis.asyncio import Redis

from core.clock import SYSTEM_CLOCK, Clock, to_iso
from core.constants import ACTOR_TYPE_USER, STRUCTURED_PROFILE_KEY_TEMPLATE
from core.exceptions import (
    AlreadyExistsError,
    NotFoundError,
    UserIsolationError,
    ValidationError,
)
from memory.structured.audit import (
    InMemoryStructuredAudit,
    StructuredAuditEvent,
    StructuredAuditSink,
)
from memory.structured.patching import apply_updates, to_json_path
from memory.structured.schemas import UserProfile
from memory.structured.versioning import OptimisticWriter


class StructuredProfileRepository:
    """RedisJSON-backed repository for user profiles."""

    def __init__(
        self,
        redis: Redis,
        *,
        audit: StructuredAuditSink | None = None,
        clock: Clock = SYSTEM_CLOCK,
        key_template: str = STRUCTURED_PROFILE_KEY_TEMPLATE,
    ) -> None:
        self._redis = redis
        self._writer = OptimisticWriter(redis)
        self._audit: StructuredAuditSink = audit or InMemoryStructuredAudit()
        self._clock = clock
        self._key_template = key_template

    def _key(self, user_id: str) -> str:
        return self._key_template.format(user_id=user_id)

    async def get(self, user_id: str) -> UserProfile | None:
        """Read a user's profile, or None if it does not exist."""
        raw = await self._redis.json().get(self._key(user_id), "$")
        if not raw:
            return None
        # RedisJSON returns a list for a '$' path; the document is the first item.
        document: dict[str, Any] = raw[0]
        profile = UserProfile.model_validate(document)
        # Defense in depth: the stored user_id must match the requested one.
        if profile.user_id != user_id:
            raise UserIsolationError(
                "Stored profile user_id does not match requested user_id",
                details={"requested": user_id, "stored": profile.user_id},
            )
        return profile

    async def create(self, user_id: str) -> UserProfile:
        """Create a fresh default profile. Raises if one already exists."""
        profile = UserProfile.new_for_user(user_id)
        created = await self._redis.json().set(
            self._key(user_id), "$", profile.model_dump(mode="json"), nx=True
        )
        if not created:
            raise AlreadyExistsError("Profile already exists", details={"user_id": user_id})
        await self._audit.record(
            StructuredAuditEvent(
                user_id=user_id,
                operation="create",
                before_json=None,
                after_json=profile.model_dump(mode="json"),
                reason="Profile created",
            )
        )
        return profile

    async def get_or_create(self, user_id: str) -> UserProfile:
        """Return the existing profile, creating a default one if absent."""
        existing = await self.get(user_id)
        if existing is not None:
            return existing
        try:
            return await self.create(user_id)
        except AlreadyExistsError:
            # A concurrent creator won the race; read theirs.
            fresh = await self.get(user_id)
            if fresh is None:  # pragma: no cover - extremely unlikely
                raise
            return fresh

    async def patch(
        self,
        user_id: str,
        *,
        updates: dict[str, Any],
        expected_version: int,
        reason: str = "",
        actor_type: str = ACTOR_TYPE_USER,
    ) -> UserProfile:
        """Apply a validated partial update under optimistic concurrency.

        Raises:
          NotFoundError           if the profile does not exist
          ValidationError         if the updates produce an invalid profile
          ConcurrencyConflictError if the stored version != expected_version
        """
        if not updates:
            raise ValidationError("No updates provided")

        current = await self.get(user_id)
        if current is None:
            raise NotFoundError("Profile does not exist", details={"user_id": user_id})

        # Validate the merged result in memory before touching Redis.
        try:
            merged = apply_updates(current, updates)
        except PydanticValidationError as exc:
            raise ValidationError(
                "Invalid profile update", details={"errors": exc.errors(include_url=False)}
            ) from exc

        path_values: list[tuple[str, object]] = [
            (to_json_path(dotted), value) for dotted, value in updates.items()
        ]
        now_iso = to_iso(self._clock.now())
        new_version = await self._writer.compare_and_set(
            key=self._key(user_id),
            expected_version=expected_version,
            updated_at_iso=now_iso,
            path_values=path_values,
        )

        merged.version = new_version
        merged.updated_at = self._clock.now()

        await self._audit.record(
            StructuredAuditEvent(
                user_id=user_id,
                operation="patch",
                before_json=current.model_dump(mode="json"),
                after_json=merged.model_dump(mode="json"),
                reason=reason or f"Patched fields: {', '.join(updates)}",
                actor_type=actor_type,
            )
        )
        return merged

    async def delete(self, user_id: str, *, reason: str = "") -> None:
        """Delete a user's profile document and record an audit event."""
        current = await self.get(user_id)
        if current is None:
            raise NotFoundError("Profile does not exist", details={"user_id": user_id})
        await self._redis.json().delete(self._key(user_id))
        await self._audit.record(
            StructuredAuditEvent(
                user_id=user_id,
                operation="delete",
                before_json=current.model_dump(mode="json"),
                after_json=None,
                reason=reason or "Profile deleted",
            )
        )
