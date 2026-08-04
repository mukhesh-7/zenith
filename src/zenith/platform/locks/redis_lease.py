"""Renewable Redis lease.

Release is a compare-and-delete rather than a DEL: a holder whose lease already
expired would otherwise delete its successor's lease, and then both run. Renewal is a
compare-and-set for the same reason. Redis runs each script atomically, so nothing
slips between the check and the write.

This is not consensus. Under a partition plus a long enough pause two holders can
briefly both believe they lead; the guarded work is idempotent downstream, and the
overlap is bounded by the renewal interval.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable
from types import TracebackType
from typing import cast

from redis.asyncio import Redis

from zenith.shared.kernel.leases import LeaseLostError
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)

_RELEASE_IF_OWNER = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
else
    return 0
end
"""

_RENEW_IF_OWNER = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('pexpire', KEYS[1], ARGV[2])
else
    return 0
end
"""


class RedisLease:
    def __init__(
        self,
        client: Redis,
        key: str,
        *,
        ttl_s: float,
        owner: str | None = None,
    ) -> None:
        self._client = client
        self._key = key
        self._ttl_ms = int(ttl_s * 1000)
        # Unguessable, or another process could release our lease by accident.
        self._owner = owner or uuid.uuid4().hex
        self._held = False

    @property
    def key(self) -> str:
        return self._key

    @property
    def held(self) -> bool:
        """What this holder believes. The lease can expire remotely while it is True;
        renewal is what turns belief into fact."""
        return self._held

    async def acquire(self) -> bool:
        acquired = await self._client.set(self._key, self._owner, nx=True, px=self._ttl_ms)
        self._held = bool(acquired)
        if self._held:
            _log.info("lease.acquired", lease=self._key, ttl_ms=self._ttl_ms)
        return self._held

    async def renew(self) -> None:
        if not self._held:
            raise LeaseLostError(f"lease {self._key} is not held")
        # redis-py shares one command mixin between its sync and async clients, so
        # `eval` is typed as `Awaitable[T] | T`.
        extended = await cast(
            "Awaitable[int]",
            self._client.eval(_RENEW_IF_OWNER, 1, self._key, self._owner, str(self._ttl_ms)),
        )
        if not extended:
            self._held = False
            _log.warning("lease.lost", lease=self._key)
            raise LeaseLostError(f"lease {self._key} expired or was taken by another owner")

    async def release(self) -> None:
        if not self._held:
            return
        await cast(
            "Awaitable[int]",
            self._client.eval(_RELEASE_IF_OWNER, 1, self._key, self._owner),
        )
        self._held = False
        _log.info("lease.released", lease=self._key)

    async def __aenter__(self) -> RedisLease:
        await self.acquire()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.release()
