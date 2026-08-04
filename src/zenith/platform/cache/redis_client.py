"""Redis connection pool.

Named `redis_client` so `import redis` inside this package resolves to the library.
"""

from __future__ import annotations

import time

from redis.asyncio import Redis

from zenith.shared.config.sections.redis import RedisSettings
from zenith.shared.kernel.health import DependencyHealth
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)


def create_redis(settings: RedisSettings) -> Redis:
    """`decode_responses=False`: stream payloads and content hashes are bytes, and
    letting the client guess at UTF-8 turns a binary capture into a decode error."""
    client: Redis = Redis.from_url(
        settings.url,
        socket_timeout=settings.socket_timeout_s,
        socket_connect_timeout=settings.socket_timeout_s,
        decode_responses=False,
        health_check_interval=30,
        retry_on_timeout=True,
    )
    return client


async def close_redis(client: Redis) -> None:
    await client.aclose()


class RedisProbe:
    def __init__(self, client: Redis, *, name: str = "redis", required: bool = True) -> None:
        self._client = client
        self._name = name
        self._required = required

    @property
    def name(self) -> str:
        return self._name

    async def check(self) -> DependencyHealth:
        started = time.monotonic()
        try:
            await self._client.ping()
        except Exception as exc:  # noqa: BLE001
            _log.warning("health.redis.failed", error=str(exc))
            return DependencyHealth.failed(
                self._name,
                detail=type(exc).__name__,
                latency_ms=round((time.monotonic() - started) * 1000, 2),
                required=self._required,
            )
        return DependencyHealth.ok(
            self._name,
            round((time.monotonic() - started) * 1000, 2),
            required=self._required,
        )
