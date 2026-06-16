"""
Optimistic concurrency for structured profiles (Instructions section 20.4).

Choice: a server-side Lua script performing compare-and-set.

Why Lua over the alternatives:
  * WATCH/MULTI/EXEC needs multiple round-trips and client retry loops.
  * A distributed lock adds a failure mode (lock held by a crashed client).
  * A single Lua script runs atomically inside Redis: it reads the current
    version, compares it to the caller's expected version, and either applies
    the partial updates and bumps the version, or fails — with no race window.

The script touches ONLY the specific JSON paths the caller names plus the
version and updated_at fields. It never rewrites the whole document, so a
field-level update can never clobber unrelated fields.
"""

import orjson
from redis.asyncio import Redis
from redis.exceptions import ResponseError

from core.exceptions import ConcurrencyConflictError, NotFoundError

# KEYS[1]              = profile key
# ARGV[1]              = expected version (integer)
# ARGV[2]              = updated_at, JSON-encoded string (e.g. "\"2026-...\"")
# ARGV[3], ARGV[4] ... = alternating JSONPath, JSON-encoded value
_CAS_LUA = """
local key = KEYS[1]
local expected = tonumber(ARGV[1])
if redis.call('EXISTS', key) == 0 then
    return redis.error_reply('PROFILE_NOT_FOUND')
end
local raw = redis.call('JSON.GET', key, '$.version')
local current = cjson.decode(raw)[1]
if current ~= expected then
    return redis.error_reply('VERSION_CONFLICT')
end
local i = 3
while i <= #ARGV do
    redis.call('JSON.SET', key, ARGV[i], ARGV[i + 1])
    i = i + 2
end
local new_version = current + 1
redis.call('JSON.SET', key, '$.version', new_version)
redis.call('JSON.SET', key, '$.updated_at', ARGV[2])
return new_version
"""


class OptimisticWriter:
    """Runs the compare-and-set script against a profile key."""

    def __init__(self, redis: Redis) -> None:
        # register_script lets redis-py cache the script via EVALSHA.
        self._script = redis.register_script(_CAS_LUA)

    async def compare_and_set(
        self,
        *,
        key: str,
        expected_version: int,
        updated_at_iso: str,
        path_values: list[tuple[str, object]],
    ) -> int:
        """Apply path updates iff the stored version equals expected_version.

        Returns the new version. Raises ConcurrencyConflictError on a version
        mismatch and NotFoundError if the profile key is missing.
        """
        # All script args are strings/ints, which is what AsyncScript accepts.
        args: list[str | int | float] = [
            expected_version,
            orjson.dumps(updated_at_iso).decode(),
        ]
        for path, value in path_values:
            args.append(path)
            args.append(orjson.dumps(value).decode())

        try:
            result = await self._script(keys=[key], args=args)
        except ResponseError as exc:
            message = str(exc)
            if "PROFILE_NOT_FOUND" in message:
                raise NotFoundError("Profile does not exist", details={"key": key}) from exc
            if "VERSION_CONFLICT" in message:
                raise ConcurrencyConflictError(
                    "Profile was modified concurrently",
                    details={"expected_version": expected_version},
                ) from exc
            raise
        return int(result)
